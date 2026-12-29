"""每次在随机独立 schema 内建表、装载、验收；不访问 public 的业务表。"""

import unittest
from contextlib import closing
from uuid import uuid4

from bs4 import BeautifulSoup
from psycopg2 import errors

from app import app
from db import ROOT, connect, seed


class System(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.namespace = "yt_" + uuid4().hex
        cls.old = app.config["CONNECT"]
        with closing(connect()) as db, db, db.cursor() as c:
            c.execute("CREATE SCHEMA " + cls.namespace)
            c.execute("SET search_path TO " + cls.namespace)
            c.execute((ROOT / "schema.sql").read_text(encoding="utf8"))
            seed(c)
        cls.addClassCleanup(cls.cleanup)
        app.config.update(TESTING=True, CONNECT=cls.connection)

    @classmethod
    def cleanup(cls):
        app.config.update(TESTING=False, CONNECT=cls.old)
        with closing(connect()) as db, db, db.cursor() as c:
            c.execute("DROP SCHEMA " + cls.namespace + " CASCADE")

    @classmethod
    def connection(cls):
        db = connect()
        with db.cursor() as c:
            c.execute("SET search_path TO " + cls.namespace)
        return db

    def query(self, statement, args=()):
        with closing(self.connection()) as db, db, db.cursor() as c:
            c.execute(statement, args)
            if c.description:
                return c.fetchone()

    def setUp(self):
        self.client = app.test_client()
        self.client.get("/login")

    def post(self, url, code=303, **data):
        with self.client.session_transaction() as session:
            data["csrf"] = session["csrf"]
        result = self.client.post(url, data=data)
        self.assertEqual(result.status_code, code, (url, result.data[:200]))
        return result

    def signup(self, name):
        self.post(
            "/register", username=name, nickname="新影迷", password="correct_password"
        )
        self.client.get("/")
        with self.client.session_transaction() as s:
            return s["uid"]

    def page(self, url):
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        return BeautifulSoup(r.data.decode(), "html.parser")

    def test_01_import(self):
        self.assertEqual(self.query("SELECT count(*) n FROM movies")["n"], 80)
        self.assertEqual(self.query("SELECT count(*) n FROM reviews")["n"], 80)
        self.assertEqual(self.query("SELECT count(*) n FROM ratings")["n"], 360)
        self.assertEqual(self.query("SELECT count(*) n FROM movie_lists")["n"], 6)
        self.assertEqual(
            self.query("SELECT count(*) n FROM list_items WHERE note<>''")["n"], 12
        )
        with closing(self.connection()) as db, db, db.cursor() as c:
            seed(c, expand=True)
            c.execute("SELECT count(*) AS n FROM movies")
            self.assertEqual(c.fetchone()["n"], 80)
        self.assertEqual(
            self.query(
                "SELECT count(*) n FROM catalog WHERE directors IS NULL OR cardinality(tags)=0"
            )["n"],
            0,
        )
        for i in range(1, 81):
            self.assertTrue((ROOT / f"static/img/{i}.jpg").is_file())
        self.assertIn("宫崎骏", self.page("/movie/5").text)

    def test_02_account(self):
        uid = self.signup("alpha")
        self.assertNotEqual(
            self.query("SELECT password_hash FROM users WHERE id=%s", (uid,))[
                "password_hash"
            ],
            "correct_password",
        )
        self.post("/logout")
        self.client.get("/")
        self.assertEqual(self.client.get("/feed").status_code, 302)
        self.post(
            "/register",
            username="ALPHA",
            nickname="新用户",
            password="correct_password",
        )
        self.assertEqual(
            self.query("SELECT count(*) n FROM users WHERE username='alpha'")["n"], 1
        )
        self.post("/login", username="alpha", password="wrongpassword")
        self.assertEqual(self.client.get("/feed").status_code, 302)
        self.post("/login", username="alpha", password="correct_password")
        self.assertIn("退出登录", self.page("/user/" + str(uid)).text)

    def test_03_filter(self):
        self.assertEqual(len(self.page("/?q=星际&tag=科幻").select(".tile")), 1)
        self.assertEqual(len(self.page("/?q=星际&tag=音乐").select(".tile")), 0)
        self.assertEqual(len(self.page("/?q=interstellar").select(".tile")), 1)
        self.assertEqual(len(self.page("/?q=%25").select(".tile")), 0)
        self.assertEqual(len(self.page("/?sort=score").select(".tile")), 24)
        self.assertEqual(self.page("/").select_one(".sectionhead small").text, "80 部")
        self.assertEqual(len(self.page("/?page=4").select(".tile")), 8)
        self.assertEqual(len(self.page("/?page=99").select(".tile")), 8)
        home = self.page("/")
        self.assertEqual(home.select_one(".slide h1").text, "超时空辉夜姬！")
        self.assertEqual(home.select_one(".tile h3").text, "肖申克的救赎")
        self.assertEqual(len(self.page("/?tag=动画").select(".tile")), 16)
        self.assertEqual(len(self.page("/?q=新海诚").select(".tile")), 5)
        self.assertEqual(
            self.page("/?q=莉兹与青鸟").select_one(".tile h3").text, "利兹与青鸟"
        )
        self.assertEqual(len(self.page("/?tag=百合").select(".tile")), 3)

    def test_04_rating(self):
        self.signup("stars")
        stats = "SELECT * FROM movie_stats WHERE movie_id=1"
        before = self.query(stats)
        self.post("/movie/1/rate", stars=2)
        r = self.query(stats)
        self.assertEqual(
            (r["votes"], r["distribution"], float(r["average"])),
            (4, [0, 1, 0, 1, 2], 4.0),
        )
        self.post("/movie/1/rate", stars=5)
        r = self.query(stats)
        self.assertEqual(
            (r["votes"], r["distribution"], float(r["average"])),
            (4, [0, 0, 0, 1, 3], 4.75),
        )
        self.post("/movie/1/rate", 400, stars=6)
        self.post("/movie/1/rate", remove=1)
        self.assertEqual(self.query(stats), before)
        ranked = [
            float(n.text.split()[-1])
            for n in self.page("/ranking").select(".rank strong")
        ]
        self.assertEqual(ranked, sorted(ranked, reverse=True))
        self.assertEqual(len(ranked), 80)

    def test_05_review_like(self):
        uid = self.signup("writer")
        self.post("/movie/2/review", body="第一稿")
        self.post("/movie/2/review", body="修订稿 <script>alert(1)</script>")
        review = self.query("SELECT * FROM reviews WHERE user_id=%s", (uid,))
        rid = review["id"]
        self.assertNotIn("第一稿", self.page("/movie/2").text)
        self.assertIn("修订稿", self.page("/movie/2").text)
        self.assertFalse(self.page("/movie/2").select("article script"))
        self.post(f"/like/{rid}", 403)
        self.post("/logout")
        self.client.get("/")
        other = self.signup("reader")
        url = f"/like/{rid}"
        self.post(url)
        self.post(url)
        count = "SELECT count(*) n FROM review_likes WHERE review_id=%s"
        self.assertEqual(self.query(count, (rid,))["n"], 1)
        with self.assertRaises(errors.UniqueViolation):
            self.query(
                "INSERT INTO review_likes(user_id,review_id) VALUES(%s,%s)",
                (other, rid),
            )
        self.post(url, remove=1)
        self.assertEqual(self.query(count, (rid,))["n"], 0)
        self.post(url)
        self.post("/logout")
        self.client.get("/")
        self.post("/login", username="writer", password="correct_password")
        self.client.get("/")
        self.post("/movie/2/review", remove=1)
        self.assertIsNone(self.query("SELECT 1 FROM reviews WHERE id=%s", (rid,)))
        self.assertEqual(self.query(count, (rid,))["n"], 0)

    def test_06_constraints(self):
        for statement, exc in [
            ("INSERT INTO ratings VALUES(1,1,3)", errors.UniqueViolation),
            ("INSERT INTO ratings VALUES(6,1,0)", errors.CheckViolation),
            ("INSERT INTO ratings VALUES(6,1,6)", errors.CheckViolation),
            ("INSERT INTO ratings VALUES(6,1,NULL)", errors.NotNullViolation),
            ("INSERT INTO ratings VALUES(6,99999,3)", errors.ForeignKeyViolation),
            ("INSERT INTO follows VALUES(1,2)", errors.UniqueViolation),
            ("INSERT INTO follows VALUES(2,2)", errors.CheckViolation),
            ("INSERT INTO watch_status VALUES(1,1,'出错')", errors.CheckViolation),
        ]:
            with self.subTest(statement=statement), self.assertRaises(exc):
                self.query(statement)

    def test_07_lists(self):
        uid = self.signup("listmaker")
        result = self.post(
            "/lists", title="我的周末", description="两部片", movie_id=1, note="第一部"
        )
        url = result.location
        self.post(url, movie_id=2, note="第二部")
        self.assertIn("第二部", self.page(url).text)
        self.assertIn("我的周末", self.page("/lists").text)
        self.assertIn("我的周末", self.page(f"/user/{uid}").text)
        self.post("/list/1", 403, action="delete")
        self.post("/list/1", 403, action="edit", title="越权")
        self.post(url, action="edit", title="周末重编", description="改过的简介")
        self.assertIn("改过的简介", self.page(url).text)
        self.post("/list/1", 403, movie_id=1)
        self.post(url, movie_id=1, action="remove")
        self.assertNotIn("第一部", self.page(url).text)
        self.post(url, action="delete")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertIsNone(
            self.query(
                "SELECT 1 FROM list_items WHERE list_id=%s", (url.split("/")[-1],)
            )
        )

    def test_08_follows(self):
        uid = self.signup("watcher")
        self.post(f"/follow/{uid}", 400)
        self.post("/follow/1")
        self.post("/follow/1")
        self.assertIn("林间放映员", self.page(f"/user/{uid}").text)
        self.assertIn("新影迷", self.page("/user/1").text)
        events = self.page("/feed").select(".event")
        self.assertTrue(events)
        self.assertTrue(all("林间放映员" in e.text for e in events))
        self.assertTrue(any("短评了" in e.text for e in events))
        self.post("/follow/1", remove=1)
        self.assertFalse(self.page("/feed").select(".event"))

    def test_09_state(self):
        uid = self.signup("mark")
        for state in ["想看", "在看", "看过"]:
            self.post("/movie/6/status", state=state)
            self.assertIn(state, self.page(f"/user/{uid}").select_one(".tile").text)
        self.post("/movie/6/status", remove=1)
        self.assertFalse(self.page(f"/user/{uid}").select(".tile"))

    def test_10_access(self):
        self.post("/movie/1/rate", 401, stars=3)
        self.assertEqual(self.client.post("/register").status_code, 400)
        self.assertEqual(self.client.get("/movie/90909").status_code, 404)
        self.signup("safeuser")
        self.post("/movie/1/review", 400, body="  ")
        self.post("/lists", 409, title="一次失败", movie_id=90909)
        self.assertIsNone(
            self.query("SELECT 1 FROM movie_lists WHERE title='一次失败'")
        )


    def test_11_settings(self):
        self.post("/register", username="setter", nickname="旧名字", password="setter-pass-1")
        self.client.get("/")
        with self.client.session_transaction() as s:
            uid = s["uid"]
        self.post("/settings", nickname="新名字")
        self.assertIn("新名字", self.page(f"/user/{uid}").text)
        self.post("/settings", 400, nickname="  ")
        old = self.query("SELECT password_hash FROM users WHERE id=%s", (uid,))[
            "password_hash"
        ]
        self.post(
            "/settings", action="password", current="not-my-pass", password="newpass123"
        )
        self.assertEqual(
            self.query("SELECT password_hash FROM users WHERE id=%s", (uid,))[
                "password_hash"
            ],
            old,
        )
        self.post(
            "/settings", action="password", current="setter-pass-1", password="newpass123"
        )
        self.assertNotEqual(
            self.query("SELECT password_hash FROM users WHERE id=%s", (uid,))[
                "password_hash"
            ],
            old,
        )
        self.post("/logout")
        self.client.get("/")
        self.post("/login", username="setter", password="newpass123")
        self.assertIn("退出登录", self.page(f"/user/{uid}").text)


if __name__ == "__main__":
    unittest.main()
