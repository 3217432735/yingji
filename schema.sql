-- 映集 · PostgreSQL 16+ / UTF-8。由 bootstrap 在一个事务中执行。
CREATE TABLE users (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username varchar(32) UNIQUE NOT NULL CHECK (username ~ '^[a-z0-9_]{3,32}$'),
    nickname varchar(30) NOT NULL CHECK (btrim(nickname) <> ''),
    password_hash text NOT NULL CHECK (length(password_hash)>0),
    is_demo boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE movies (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    douban_id bigint NOT NULL UNIQUE CHECK (douban_id>0),
    title varchar(160) NOT NULL CHECK (btrim(title)<>''),
    original_title text NOT NULL,
    year smallint NOT NULL CHECK (year BETWEEN 1888 AND 2200),
    region text NOT NULL,
    synopsis text NOT NULL CHECK (btrim(synopsis)<>''),
    douban_score numeric(3,1) NOT NULL CHECK (douban_score BETWEEN 0 AND 10),
    poster text NOT NULL,
    backdrop text
);
CREATE TABLE directors (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name)<>'')
);
CREATE TABLE movie_directors (
    movie_id integer REFERENCES movies ON DELETE CASCADE,
    director_id integer REFERENCES directors ON DELETE RESTRICT,
    credit smallint NOT NULL CHECK (credit>0),
    PRIMARY KEY(movie_id,director_id), UNIQUE(movie_id,credit)
);
CREATE TABLE tags (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name varchar(30) UNIQUE NOT NULL CHECK (btrim(name)<>'')
);
CREATE TABLE movie_tags (
    movie_id integer REFERENCES movies ON DELETE CASCADE,
    tag_id integer REFERENCES tags ON DELETE RESTRICT,
    PRIMARY KEY(movie_id,tag_id)
);
CREATE TABLE ratings (
    user_id integer REFERENCES users ON DELETE CASCADE,
    movie_id integer REFERENCES movies ON DELETE CASCADE,
    stars smallint NOT NULL CHECK (stars BETWEEN 1 AND 5),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(user_id,movie_id)
);
CREATE TABLE watch_status (
    user_id integer REFERENCES users ON DELETE CASCADE,
    movie_id integer REFERENCES movies ON DELETE CASCADE,
    state varchar(2) NOT NULL CHECK (state IN ('想看','在看','看过')),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(user_id,movie_id)
);
CREATE TABLE reviews (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id integer NOT NULL REFERENCES users ON DELETE CASCADE,
    movie_id integer NOT NULL REFERENCES movies ON DELETE CASCADE,
    body varchar(500) NOT NULL CHECK (btrim(body)<>''),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(user_id,movie_id)
);
CREATE TABLE review_likes (
    user_id integer REFERENCES users ON DELETE CASCADE,
    review_id integer REFERENCES reviews ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(user_id,review_id)
);
CREATE TABLE movie_lists (
    id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id integer NOT NULL REFERENCES users ON DELETE CASCADE,
    title varchar(60) NOT NULL CHECK(btrim(title)<>''),
    description varchar(300) NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE list_items (
    list_id integer REFERENCES movie_lists ON DELETE CASCADE,
    movie_id integer REFERENCES movies ON DELETE CASCADE,
    note varchar(200) NOT NULL DEFAULT '',
    added_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(list_id,movie_id)
);
CREATE TABLE follows (
    follower_id integer REFERENCES users ON DELETE CASCADE,
    followed_id integer REFERENCES users ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(follower_id,followed_id), CHECK (follower_id<>followed_id)
);
CREATE INDEX movies_title_idx ON movies(title);
CREATE INDEX director_movies_idx ON movie_directors(director_id,movie_id);
CREATE INDEX tag_movies_idx ON movie_tags(tag_id,movie_id);
CREATE INDEX ratings_movie_idx ON ratings(movie_id,stars);
CREATE INDEX reviews_movie_idx ON reviews(movie_id,updated_at DESC);
CREATE INDEX review_likes_review_idx ON review_likes(review_id);
CREATE INDEX lists_user_idx ON movie_lists(user_id,created_at DESC);
CREATE INDEX items_movie_idx ON list_items(movie_id);
CREATE INDEX follows_reverse_idx ON follows(followed_id,follower_id);
CREATE INDEX status_user_idx ON watch_status(user_id,state,updated_at DESC);

-- 先按影片聚合，避免多个标签与多条评价交叉连接后重复计数。
CREATE VIEW movie_stats AS
 SELECT m.id AS movie_id, avg(r.stars) AS average, count(r.stars) AS votes,
        ARRAY[count(*) FILTER(WHERE stars=1), count(*) FILTER(WHERE stars=2),
              count(*) FILTER(WHERE stars=3), count(*) FILTER(WHERE stars=4),
              count(*) FILTER(WHERE stars=5)] AS distribution
 FROM movies m LEFT JOIN ratings r ON r.movie_id=m.id GROUP BY m.id;

CREATE VIEW catalog AS
 SELECT m.*,s.average,s.votes,s.distribution,
   ARRAY(SELECT t.name FROM movie_tags mt JOIN tags t ON t.id=mt.tag_id
         WHERE mt.movie_id=m.id ORDER BY t.id) AS tags,
   (SELECT string_agg(d.name,' / ' ORDER BY md.credit) FROM movie_directors md
     JOIN directors d ON d.id=md.director_id WHERE md.movie_id=m.id) AS directors
 FROM movies m JOIN movie_stats s ON s.movie_id=m.id;

CREATE VIEW activities AS
 SELECT user_id,movie_id,'评分' AS kind,stars,NULL::text AS body,updated_at FROM ratings
 UNION ALL
 SELECT user_id,movie_id,'短评',NULL,body,updated_at FROM reviews;
