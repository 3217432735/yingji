"""映集。GET 返回 HTML，表单 POST 成功后统一 303 跳转。"""

import os
import re
import secrets

from flask import Flask, abort, flash, g, redirect, render_template, request, session
from psycopg2 import IntegrityError, errors
from werkzeug.security import check_password_hash, generate_password_hash

from db import connect

app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=128 * 1024,
    CONNECT=connect,
)
STATES = ["想看", "在看", "看过"]
PAGE_SIZE = 24
FEED_PAGE = 20


def sql(query, params=()):
    g.cursor.execute(query, params)
    return g.cursor


def one(query, *params):
    return sql(query, params).fetchone()


def many(query, *params):
    return sql(query, params).fetchall()


def require(row):
    if not row:
        abort(404)
    return row


def field(key, limit, optional=False):
    value = request.form.get(key, "").strip()
    if len(value) > limit or not optional and not value or "\0" in value:
        abort(400, "输入为空或超过长度限制")
    return value


def number(key):
    raw = field(key, 10)
    if not raw.isascii() or not raw.isdecimal() or not 0 < int(raw) < 2**31:
        abort(400)
    return int(raw)


def back():
    target = request.form.get("back", "/")
    if not re.fullmatch(r"/(?!/)[^\\\r\n]*", target):
        return "/"
    return target


def page_arg():
    raw = request.args.get("page", "")
    if raw.isascii() and raw.isdecimal() and 0 < int(raw) < 100000:
        return int(raw)
    return 1


def done(message, path=None):
    flash(message)
    return redirect(path or back(), 303)


@app.before_request
def begin():
    if request.endpoint == "static":
        return
    g.db = app.config["CONNECT"]()
    g.cursor = g.db.cursor()
    g.user = one(
        "SELECT id,nickname,username FROM users WHERE id=%s", session.get("uid")
    )
    g.uid = g.user["id"] if g.user else None
    g.csrf = session.setdefault("csrf", secrets.token_hex(24))
    if request.method == "POST":
        if request.form.get("csrf") != g.csrf:
            abort(400, "页面已过期，请刷新后重试")
        if not g.user and request.endpoint not in ("login", "register"):
            abort(401)


@app.after_request
def commit(response):
    if "db" in g:
        if response.status_code < 400:
            g.db.commit()
        else:
            g.db.rollback()
        response.headers["Cache-Control"] = "no-store"
    return response


@app.teardown_request
def close(error):
    if "db" in g:
        g.db.close()


@app.errorhandler(IntegrityError)
def constraint(error):
    g.db.rollback()
    msg = (
        "已存在相同记录"
        if isinstance(error, errors.UniqueViolation)
        else "关联记录不存在或数值不合法"
    )
    return render_template("error.html", message=msg), 409


@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(403)
@app.errorhandler(404)
def problem(error):
    messages = {
        400: "输入内容有误",
        401: "请先登录",
        403: "无权修改这条记录",
        404: "没有找到这条记录",
    }
    return render_template("error.html", message=messages[error.code]), error.code


@app.post("/register")
def register():
    username = field("username", 32).lower()
    password = request.form.get("password", "")
    if not re.fullmatch("[a-z0-9_]{3,32}", username) or not 8 <= len(password) <= 128:
        return done(
            "用户名需为 3–32 位字母、数字或下划线，密码至少 8 位", "/login?signup=1"
        )
    u = one(
        """INSERT INTO users(username,nickname,password_hash) VALUES(%s,%s,%s)
             ON CONFLICT(username) DO NOTHING RETURNING id""",
        username,
        field("nickname", 30),
        generate_password_hash(password),
    )
    if not u:
        return done("用户名已被使用", "/login?signup=1")
    session.clear()
    session["uid"] = u["id"]
    return done("欢迎加入映集")


@app.get("/login")
def access():
    return render_template("login.html", signup="signup" in request.args)


@app.post("/login")
def login():
    u = one(
        "SELECT id,password_hash FROM users WHERE username=%s",
        field("username", 32).lower(),
    )
    if not u or not check_password_hash(
        u["password_hash"], request.form.get("password", "")
    ):
        return done("账号或密码错误", "/login")
    session.clear()
    session["uid"] = u["id"]
    return done("登录成功")


@app.post("/logout")
def logout():
    session.clear()
    return done("已退出登录", "/")


@app.post("/settings")
def settings():
    if request.form.get("action") == "password":
        row = one("SELECT password_hash FROM users WHERE id=%s", g.uid)
        new = request.form.get("password", "")
        if not check_password_hash(row["password_hash"], request.form.get("current", "")):
            return done("当前密码不正确", f"/user/{g.uid}")
        if not 8 <= len(new) <= 128:
            return done("新密码至少 8 位", f"/user/{g.uid}")
        sql(
            "UPDATE users SET password_hash=%s WHERE id=%s",
            (generate_password_hash(new), g.uid),
        )
        return done("密码已修改", f"/user/{g.uid}")
    sql(
        "UPDATE users SET nickname=%s WHERE id=%s",
        (field("nickname", 30), g.uid),
    )
    return done("昵称已修改", f"/user/{g.uid}")


@app.get("/")
def home():
    q = request.args.get("q", "").strip()[:100]
    tag = request.args.get("tag", "")
    sort = request.args.get("sort", "")
    order = {
        "year": "m.year DESC,m.id",
        "score": "m.average DESC NULLS LAST,m.votes DESC,m.id",
    }.get(sort, "m.id")
    # 两种常见译名都能检索同一部电影。
    term = q.replace("莉兹", "利兹").replace("利茲", "利兹")
    where = """FROM catalog m WHERE
        (strpos(lower(m.title),lower(%s))>0 OR strpos(lower(m.original_title),lower(%s))>0
         OR strpos(lower(m.directors),lower(%s))>0)
        AND (%s='' OR %s=ANY(m.tags))"""
    filters = (term, q, q, tag, tag)
    total = one("SELECT count(*) AS n " + where, *filters)["n"]
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(page_arg(), pages)
    rows = many(
        "SELECT * " + where + " ORDER BY " + order + " LIMIT %s OFFSET %s",
        *filters,
        PAGE_SIZE,
        (page - 1) * PAGE_SIZE,
    )
    picks = [37825206, 1889243, 30402296, 1293839, 27062637]
    featured = (
        []
        if q or tag or sort
        else many(
            """SELECT * FROM catalog
        WHERE douban_id=ANY(%s) ORDER BY array_position(%s::bigint[],douban_id)""",
            picks,
            picks,
        )
    )
    return render_template(
        "home.html",
        movies=rows,
        tags=many("SELECT name FROM tags ORDER BY id"),
        q=q,
        tag=tag,
        sort=sort,
        featured=featured,
        total=total,
        page=page,
        pages=pages,
    )


@app.get("/ranking")
def ranking():
    return render_template(
        "ranking.html",
        movies=many(
            "SELECT * FROM catalog WHERE votes>0 ORDER BY average DESC,votes DESC,id"
        ),
    )


@app.get("/movie/<int:mid>")
def movie(mid):
    m = require(one("SELECT * FROM catalog WHERE id=%s", mid))
    reviews = many(
        """SELECT r.*,u.nickname,ra.stars,(SELECT count(*) FROM review_likes l WHERE l.review_id=r.id) likes,
           EXISTS(SELECT 1 FROM review_likes l WHERE l.review_id=r.id AND l.user_id=%s) liked
           FROM reviews r JOIN users u ON u.id=r.user_id LEFT JOIN ratings ra USING(user_id,movie_id)
           WHERE r.movie_id=%s ORDER BY r.updated_at DESC,r.id DESC""",
        g.uid,
        mid,
    )
    mine = one(
        """SELECT w.state,r.stars,v.body FROM movies m
        LEFT JOIN watch_status w ON w.movie_id=m.id AND w.user_id=%s
        LEFT JOIN ratings r ON r.movie_id=m.id AND r.user_id=%s
        LEFT JOIN reviews v ON v.movie_id=m.id AND v.user_id=%s WHERE m.id=%s""",
        g.uid,
        g.uid,
        g.uid,
        mid,
    )
    lists = many(
        """SELECT l.*,i.movie_id FROM movie_lists l LEFT JOIN list_items i ON l.id=i.list_id AND i.movie_id=%s
                  WHERE l.user_id=%s ORDER BY l.created_at DESC""",
        mid,
        g.uid,
    )
    return render_template(
        "movie.html", m=m, reviews=reviews, mine=mine, lists=lists, states=STATES
    )


@app.post("/movie/<int:mid>/<action>")
def opinion(mid, action):
    require(one("SELECT id FROM movies WHERE id=%s", mid))
    tables = {
        "rate": ("ratings", "stars"),
        "review": ("reviews", "body"),
        "status": ("watch_status", "state"),
    }
    if action not in tables:
        abort(404)
    # 表名和列名只取内部白名单，值全部使用绑定参数。
    table, column = tables[action]
    if request.form.get("remove"):
        sql(f"DELETE FROM {table} WHERE user_id=%s AND movie_id=%s", (g.uid, mid))
        return done("已移除")
    value = number(column) if action == "rate" else field(column, 500)
    if action == "rate" and value > 5 or action == "status" and value not in STATES:
        abort(400)
    sql(
        f"""INSERT INTO {table}(user_id,movie_id,{column}) VALUES(%s,%s,%s)
            ON CONFLICT(user_id,movie_id) DO UPDATE SET {column}=excluded.{column},updated_at=now()""",
        (g.uid, mid, value),
    )
    return done("已保存")


@app.post("/like/<int:rid>")
def like(rid):
    r = require(one("SELECT user_id FROM reviews WHERE id=%s", rid))
    if r["user_id"] == g.uid:
        abort(403)
    toggle("review_likes", "user_id", "review_id", rid)
    return done("已取消点赞" if request.form.get("remove") else "已点赞")


def toggle(table, owner, target, key):
    if request.form.get("remove"):
        sql(f"DELETE FROM {table} WHERE {owner}=%s AND {target}=%s", (g.uid, key))
    else:
        sql(
            f"INSERT INTO {table}({owner},{target}) VALUES(%s,%s) ON CONFLICT DO NOTHING",
            (g.uid, key),
        )


@app.post("/follow/<int:uid>")
def follow(uid):
    if uid == g.uid:
        abort(400)
    require(one("SELECT id FROM users WHERE id=%s", uid))
    toggle("follows", "follower_id", "followed_id", uid)
    return done("已取消关注" if request.form.get("remove") else "已关注")


def collections(uid=None):
    return many(
        """SELECT l.*,u.nickname,ARRAY(SELECT poster FROM list_items i JOIN movies m ON m.id=i.movie_id
    WHERE i.list_id=l.id ORDER BY added_at DESC,m.id) covers FROM movie_lists l JOIN users u ON u.id=l.user_id
        WHERE %s IS NULL OR l.user_id=%s ORDER BY l.created_at DESC,l.id""",
        uid,
        uid,
    )


@app.get("/lists")
def lists():
    return render_template("lists.html", lists=collections())


@app.post("/lists")
def new_list():
    row = one(
        "INSERT INTO movie_lists(user_id,title,description) VALUES(%s,%s,%s) RETURNING id",
        g.uid,
        field("title", 60),
        field("description", 300, True),
    )
    if request.form.get("movie_id"):
        sql(
            "INSERT INTO list_items(list_id,movie_id,note) VALUES(%s,%s,%s)",
            (row["id"], number("movie_id"), field("note", 200, True)),
        )
    return done("片单已创建", f"/list/{row['id']}")


@app.get("/list/<int:lid>")
def collection(lid):
    item = require(
        one(
            "SELECT l.*,u.nickname FROM movie_lists l JOIN users u ON u.id=l.user_id WHERE l.id=%s",
            lid,
        )
    )
    rows = many(
        """SELECT m.*,i.note FROM list_items i JOIN catalog m ON i.movie_id=m.id
        WHERE i.list_id=%s ORDER BY i.added_at DESC,m.id""",
        lid,
    )
    options = many(
        """SELECT id,title FROM movies WHERE NOT EXISTS(
        SELECT 1 FROM list_items WHERE movie_id=movies.id AND list_id=%s) ORDER BY id""",
        lid,
    )
    return render_template("list.html", item=item, movies=rows, options=options)


@app.post("/list/<int:lid>")
def change_list(lid):
    row = require(one("SELECT user_id FROM movie_lists WHERE id=%s FOR UPDATE", lid))
    if row["user_id"] != g.uid:
        abort(403)
    action = request.form.get("action", "add")
    if action == "delete":
        sql("DELETE FROM movie_lists WHERE id=%s", (lid,))
        return done("片单已删除", "/lists")
    if action == "remove":
        sql(
            "DELETE FROM list_items WHERE list_id=%s AND movie_id=%s",
            (lid, number("movie_id")),
        )
    elif action == "add":
        sql(
            """INSERT INTO list_items(list_id,movie_id,note) VALUES(%s,%s,%s)
        ON CONFLICT(list_id,movie_id) DO UPDATE SET note=excluded.note""",
            (lid, number("movie_id"), field("note", 200, True)),
        )
    elif action == "edit":
        sql(
            "UPDATE movie_lists SET title=%s,description=%s WHERE id=%s",
            (field("title", 60), field("description", 300, True), lid),
        )
        return done("片单信息已更新", f"/list/{lid}")
    else:
        abort(400)
    return done("片单已更新", f"/list/{lid}")


def activity(uid, feed=False, limit=None, offset=0):
    condition = (
        "a.user_id IN (SELECT followed_id FROM follows WHERE follower_id=%s)"
        if feed
        else "a.user_id=%s"
    )
    query = (
        """SELECT a.*,m.title,m.poster,u.nickname FROM activities a JOIN movies m ON m.id=a.movie_id
        JOIN users u ON u.id=a.user_id WHERE """
        + condition
        + " ORDER BY a.updated_at DESC,a.movie_id DESC"
    )
    if limit is None:
        return many(query, uid)
    return many(query + " LIMIT %s OFFSET %s", uid, limit, offset)


@app.get("/user/<int:uid>")
def profile(uid):
    user = require(
        one("SELECT id,nickname,username,created_at FROM users WHERE id=%s", uid)
    )
    fans = many(
        "SELECT id,nickname FROM users JOIN follows ON id=follower_id WHERE followed_id=%s",
        uid,
    )
    following = many(
        "SELECT id,nickname FROM users JOIN follows ON id=followed_id WHERE follower_id=%s",
        uid,
    )
    states = many(
        """SELECT m.*,w.state FROM watch_status w JOIN catalog m ON w.movie_id=m.id
                   WHERE w.user_id=%s ORDER BY w.updated_at DESC""",
        uid,
    )
    return render_template(
        "profile.html",
        user=user,
        fans=fans,
        following=following,
        watching=states,
        followed=any(f["id"] == g.uid for f in fans),
        lists=collections(uid),
        events=activity(uid),
    )


@app.get("/feed")
def feed():
    if not g.user:
        return redirect("/login?next=/feed")
    people = many(
        """SELECT id,nickname FROM users WHERE id<>%s AND id NOT IN (
        SELECT followed_id FROM follows WHERE follower_id=%s) ORDER BY id DESC LIMIT 8""",
        g.uid,
        g.uid,
    )
    total = one(
        """SELECT count(*) AS n FROM activities WHERE user_id IN (
        SELECT followed_id FROM follows WHERE follower_id=%s)""",
        g.uid,
    )["n"]
    pages = max(1, -(-total // FEED_PAGE))
    page = min(page_arg(), pages)
    return render_template(
        "feed.html",
        events=activity(g.uid, True, FEED_PAGE, (page - 1) * FEED_PAGE),
        people=people,
        page=page,
        pages=pages,
    )