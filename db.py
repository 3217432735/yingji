import json
import os
from contextlib import closing
from pathlib import Path

import psycopg2
from psycopg2.extras import RealDictCursor
from werkzeug.security import generate_password_hash

ROOT = Path(__file__).resolve().parent
BASE = Path(
    os.getenv(
        "YINGJI_HOME", Path(os.getenv("LOCALAPPDATA", Path.home())) / "YingjiPG17"
    )
).resolve()
DB_PORT = int(os.getenv("YINGJI_DB_PORT", "55439"))
URL = os.getenv("DATABASE_URL")


def connect(database="yingji"):
    if URL:
        return psycopg2.connect(URL, cursor_factory=RealDictCursor)
    return psycopg2.connect(
        host="127.0.0.1",
        port=DB_PORT,
        user="yingji",
        dbname=database,
        password=(BASE / "db.key").read_text().strip(),
        cursor_factory=RealDictCursor,
    )


def seed(c):
    """仅向新建的空表导入，全部使用 RETURNING 获得真实主键。"""
    rows = json.loads((ROOT / "data/movies.json").read_text(encoding="utf8"))

    def insert(sql, args):
        c.execute(sql + " RETURNING id", args)
        return c.fetchone()["id"]

    users = []
    for i, name in enumerate(
        ["林间放映员", "阿岚", "冬眠的鲸", "橘子汽水", "三月来信", "远山"]
    ):
        users.append(
            insert(
                "INSERT INTO users(username,nickname,password_hash,is_demo) VALUES(%s,%s,%s,true)",
                (f"film{i + 1}", name, generate_password_hash("yingji2026")),
            )
        )
    directors, tags, movies = {}, {}, {}
    for i, m in enumerate(rows):
        mid = insert(
            """INSERT INTO movies(douban_id,title,original_title,year,region,synopsis,douban_score,poster,backdrop)
            VALUES (%(douban_id)s,%(title)s,%(original_title)s,%(year)s,%(region)s,%(synopsis)s,%(douban_score)s,%(poster)s,%(backdrop)s)""",
            m,
        )
        movies[m["title"]] = mid
        for order, d in enumerate(m["directors"], 1):
            if d not in directors:
                directors[d] = insert("INSERT INTO directors(name) VALUES(%s)", (d,))
            c.execute(
                "INSERT INTO movie_directors VALUES(%s,%s,%s)",
                (mid, directors[d], order),
            )
        for t in m["tags"]:
            if t not in tags:
                tags[t] = insert("INSERT INTO tags(name) VALUES(%s)", (t,))
            c.execute("INSERT INTO movie_tags VALUES(%s,%s)", (mid, tags[t]))
        # 本站演示评分，不代表豆瓣用户的实际投票。
        for j in range(3 + i % 4):
            uid = users[(i + j) % 6]
            stars = 5 if (i * j + 2 * j + i) % 7 < 4 else 4 if (i + j) % 5 else 3
            c.execute(
                """INSERT INTO ratings VALUES(%s,%s,%s, now()-%s*interval '1 hour')""",
                (uid, mid, stars, 2 * i + j + 1),
            )
        c.execute(
            """INSERT INTO reviews(user_id,movie_id,body,created_at,updated_at)
                      SELECT %s,%s,%s,ts,ts FROM (SELECT now()-%s*interval '1 hour' ts) x""",
            (users[i % 6], mid, m["review"], 2 * i + 1),
        )
    for i, (title, desc, names) in enumerate(
        [
            (
                "通往夏天的隧道",
                "把树影、蝉鸣和童年的冒险收进同一张片单。",
                ["龙猫", "千与千寻", "天空之城", "怦然心动"],
            ),
            (
                "宇宙深处的回信",
                "从一粒尘埃出发，穿过梦境和星海。",
                ["星际穿越", "机器人总动员", "盗梦空间", "楚门的世界"],
            ),
            (
                "音乐响起时",
                "给所有在银幕前舍不得离场的人。",
                ["海上钢琴师", "放牛班的春天", "寻梦环游记", "钢琴家"],
            ),
            (
                "一场关于选择的辩论",
                "当真相只有一部分，选择就变得格外困难。",
                ["十二怒汉", "控方证人", "无间道", "蝙蝠侠：黑暗骑士"],
            ),
        ]
    ):
        lid = insert(
            "INSERT INTO movie_lists(user_id,title,description) VALUES(%s,%s,%s)",
            (users[i], title, desc),
        )
        for name in names:
            c.execute(
                "INSERT INTO list_items(list_id,movie_id) VALUES(%s,%s)",
                (lid, movies[name]),
            )
    c.execute(
        "INSERT INTO follows(follower_id,followed_id) VALUES(%s,%s),(%s,%s)",
        (users[0], users[1], users[2], users[0]),
    )
    c.execute(
        "INSERT INTO watch_status(user_id,movie_id,state) VALUES(%s,%s,'想看')",
        (users[0], movies["龙猫"]),
    )


def initialize():
    if not URL:
        with closing(connect("postgres")) as admin:
            admin.autocommit = True
            with admin.cursor() as c:
                c.execute("SELECT 1 FROM pg_database WHERE datname='yingji'")
                if not c.fetchone():
                    c.execute("CREATE DATABASE yingji")
    with closing(connect()) as db, db, db.cursor() as c:
        c.execute("SELECT pg_advisory_xact_lock(202655439)")
        c.execute("SELECT to_regclass('public.movies') AS table_name")
        if not c.fetchone()["table_name"]:
            c.execute((ROOT / "schema.sql").read_text(encoding="utf8"))
        c.execute("SELECT count(*) AS n FROM movies")
        if not c.fetchone()["n"]:
            seed(c)
        c.execute("SELECT count(*) AS n FROM catalog")
        print("Movies:", c.fetchone()["n"])


if __name__ == "__main__":
    initialize()
