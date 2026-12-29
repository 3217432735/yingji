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


THEMES = [
    (
        "她们之间的留白",
        "从月读的舞台到北宇治的音乐教室，听她们把心意藏进歌里、画里和信里。",
        [
            (37825206, "故事从竹取物语借来一个开头，把结局的决定权交给了彩叶和辉夜。"),
            (27062637, "请戴上耳机，从第一声脚步听到最后一声。"),
            (26999591, "花坛离跑道只有几步，毕业后要走的路却远得多。"),
            (30257175, "留意两个人互相观察的小动作，再回头看看那幅画。"),
            (10757577, "同一场餐厅里的告别，开头和结尾看起来截然不同。"),
            (1421278, "喜欢她们在舞池里终于不再四处张望的那一刻。"),
            (33420285, "写信的人、署名的人和收信的人，谁先读懂了谁？"),
        ],
    ),
    (
        "新海诚的晴雨表",
        "从一列雪夜慢车开始，沿着雨声、彗星和云隙里的光，看五次相遇与告别。",
        [
            (2043546, "雪把一段普通的车程拉成了整个冬天。"),
            (20470074, "雨停了，凉亭里的两个人还会再见吗？"),
            (26683290, "把注意力留给绳结、掌心和那几分钟的黄昏。"),
            (30402296, "站在屋顶看雨云裂开，再想想一座城和一个人的分量。"),
            (35371261, "每次关上门之前，听一听废墟里曾经的日常。"),
        ],
    ),
]


def seed(c, *, expand=False):
    """新库完整导入。旧库用豆瓣 ID 识别新增条目，不重建已有互动。"""
    rows = json.loads((ROOT / "data/movies.json").read_text(encoding="utf8"))

    def insert(sql, args):
        c.execute(sql + " RETURNING id", args)
        return c.fetchone()["id"]

    directors, tags, movies = {}, {}, {}
    existing = {}
    if expand:
        c.execute("SELECT douban_id,id FROM movies")
        existing = {r["douban_id"]: r["id"] for r in c.fetchall()}
        # 只升级本项目的首批片库，不向任意非空库中写入演示数据。
        if not all(m["douban_id"] in existing for m in rows[:50]):
            return
        if all(m["douban_id"] in existing for m in rows):
            return
        c.execute(
            "SELECT id FROM users WHERE is_demo AND username ~ '^film[1-6]$' ORDER BY username"
        )
        users = [u["id"] for u in c.fetchall()]
        if len(users) != 6:
            raise ValueError("原演示账号不完整，请核对后再升级片库")
        c.execute("SELECT id,name FROM tags")
        tags = {r["name"]: r["id"] for r in c.fetchall()}
        c.execute("SELECT id,name FROM directors ORDER BY id DESC")
        directors = {r["name"]: r["id"] for r in c.fetchall()}
    else:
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
    for i, m in enumerate(rows):
        if m["douban_id"] in existing:
            continue
        mid = insert(
            """INSERT INTO movies(douban_id,title,original_title,year,region,synopsis,douban_score,poster,backdrop)
            VALUES (%(douban_id)s,%(title)s,%(original_title)s,%(year)s,%(region)s,%(synopsis)s,%(douban_score)s,%(poster)s,%(backdrop)s)""",
            m,
        )
        movies[m["title"]] = mid
        existing[m["douban_id"]] = mid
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
    if not expand:
        _original_lists(c, users, movies, insert)
    for owner, (title, description, entries) in zip(users[4:], THEMES):
        if not all(k in existing for k, _ in entries):
            continue
        c.execute(
            "SELECT 1 FROM movie_lists WHERE user_id=%s AND title=%s", (owner, title)
        )
        if c.fetchone():
            continue
        lid = insert(
            "INSERT INTO movie_lists(user_id,title,description,created_at) VALUES(%s,%s,%s,clock_timestamp())",
            (owner, title, description),
        )
        for pos, (key, note) in enumerate(entries):
            c.execute(
                """INSERT INTO list_items(list_id,movie_id,note,added_at)
                         VALUES(%s,%s,%s,now()-%s*interval '1 second')""",
                (lid, existing[key], note, pos),
            )


def _original_lists(c, users, movies, insert):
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
        seed(c, expand=bool(c.fetchone()["n"]))
        c.execute("SELECT count(*) AS n FROM catalog")
        print("Movies:", c.fetchone()["n"])


if __name__ == "__main__":
    initialize()
