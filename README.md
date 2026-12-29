# 映集 · Yingji

本地电影评分与兴趣社区。Python、Flask、Jinja、psycopg2 和 PostgreSQL 17。项目包含 80 部电影、23 个标签、67 位导演、6 位演示用户、360 条演示评分、80 条示例短评和 6 张片单。

![映集首页](docs/home.png)

## Windows 快速运行

1. 解压项目，进入 yingji 目录。准备 64 位 Windows、Python 3.11 及以上版本、Node.js 和 npm。当前电脑已经配好环境。
2. 双击 **启动映集.cmd**。首次运行如缺少依赖会调用 pip，找不到专用数据库程序时会通过 npm 下载 Windows x64 PostgreSQL 17.10 二进制包。首次安装需要网络。启动后浏览器可访问 [映集首页](http://127.0.0.1:5086/)。
3. 点击登录，输入 `film1` 和 `yingji2026`。另有 film2 至 film6，密码相同。也可以注册自己的账号。演示账号公开，请勿录入私人信息。
4. 在终端中按 Ctrl+C 停止网站。数据库继续在本地运行，数据保留。如需关闭专用数据库，先关闭网站，然后运行 `python start.py --stop-db`。下一次启动自动重新连接。

也可在项目根目录执行以下命令。

```powershell
python -m pip install -r requirements.txt
python start.py --init
python start.py
```

初始化模式会启动独立实例，创建 yingji 数据库，在空库执行 schema.sql，并从 data/movies.json 事务导入样本。正常启动也包含该流程。原有 50 部电影的实例会按豆瓣 ID 补入新增条目，保留已有记录。重复启动不会重建表或覆盖用户操作。

默认数据库目录为 `%LOCALAPPDATA%\YingjiPG17`，监听 127.0.0.1 的 55439 端口。实例目录内的 db.key 是随机生成的本机数据库密码，请勿提交。程序不会修改系统 PostgreSQL 服务。Windows 用户目录含中文导致 initdb 报编码错误时，在首次启动前把环境变量 YINGJI_HOME 指向可写的英文路径，例如 `D:\YingjiPG17`。可在启动前设置 YINGJI_DB_PORT 及 PORT 修改数据库及网站端口。默认每次重启网站都会更换会话密钥，重启后需重新登录。

## 使用已有 PostgreSQL

适合其他系统，或没有 npm 的机器。请准备独立空数据库。已有其他数据的库不要用来初始化。以下示例使用能创建数据库的本地角色，连接认证按本机设置替换。

```powershell
createdb -U postgres -E UTF8 yingji
$env:DATABASE_URL = "postgresql://postgres:你的密码@127.0.0.1:5432/yingji"
python -m pip install -r requirements.txt
python start.py --init
python start.py
```

设置 DATABASE_URL 后，启动器跳过内置服务器管理。Linux 或 macOS 可用 export 设置同名变量。也可在空库先执行 `psql -d yingji -v ON_ERROR_STOP=1 -f schema.sql`，再运行初始化命令装载数据。测试角色还需要在该数据库中创建 schema 的权限。面向本机课程演示使用，请勿将开发服务器暴露到公网。

## 采集和导入

- [豆瓣公开榜单第 1 页](https://movie.douban.com/top250?start=0)、[第 2 页](https://movie.douban.com/top250?start=25)和[第 3 页](https://movie.douban.com/top250?start=50)提供 68 部电影的基础资料。另 12 部根据公开电影资料整理在 [补充条目](data/supplement.json)，以豆瓣 ID 关联详情页。分类含本站主题标签，十分制评分为公开资料快照，可能与实时评分不同。
- `python scripts/collect.py` 低频读取前三页，按 ID 合并补充条目，解析导演并去重标签与条目，按豆瓣 ID 合并 data/editorial.json，写入 data/movies.json。访问受限时停止。缓存完整后可用 `python scripts/collect.py --offline` 再次清洗。缓存仅保存在本机 .local 目录，压缩包直接提供清洗后的 JSON，无需重新联网。
- 详情页访问受限。中文简介和每片一条短评为项目编写的示例，演示账号及五星投票由 db.py 构造，不代表豆瓣用户的真实评论与投票。豆瓣分数、本站均分分别显示。外文名、图片对应关系见 [TMDB 图片来源清单](data/images.json)。图片仅供本地课程展示，权利归各自权利人。This product uses TMDB data and images but is not endorsed or certified by TMDB.
- 首次启动时 db.py 的 seed 函数按外键依赖顺序导入。旧库增量导入依赖原始片库与 6 个演示账号。重新采集不自动覆盖现有数据库，核对新 JSON 后使用新的空库验证。榜单条目变化时先补齐编辑稿并核对关联图片、演示片单。

## 测试与演示

```powershell
python -m unittest discover -v
```

初始化后保持 PostgreSQL 运行即可，测试不要求启动网站。测试自动建立随机隔离 schema，结束后清理自己的测试对象。

在首页可按片名或导演搜索，点击“更多”可选择其他分类。片单广场可查看主题片单及逐片推荐语。

建议注册两个账号，先用甲打开《千与千寻》，标记、评分、写短评并创建片单。用乙访问甲的短评，点赞后点昵称关注。进入关注动态查看甲的评分与短评，再切回甲修改或清除评分，对比总人数和星级分布。点击自己的昵称可管理记录并退出登录。

## 文件导航

|文件|用途|
|---|---|
|start.py、启动映集.cmd|数据库启动、初始化与网页入口|
|app.py、templates、static|业务逻辑、页面和本地素材|
|schema.sql、db.py|建表、视图、数据库连接及事务导入|
|scripts/collect.py、data|榜单采集、清洗、编辑稿与示例数据|
|tests/test_system.py|PostgreSQL 集成测试|
|[数据库设计说明](docs/数据库设计.md)|ER 图、字段字典、索引与统计逻辑|
|[测试记录](docs/测试记录.md)|可复现的步骤、预期及实际结果|
|[项目完成报告](docs/项目完成报告.md)|系统设计、核心接口和问题处理|
