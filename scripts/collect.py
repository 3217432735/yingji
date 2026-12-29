"""公开榜单抓取、清洗，可用 --offline 重新处理已保存的 HTML。"""

import argparse
import json
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
URL = "https://movie.douban.com/top250?start="
CACHE = ROOT / ".local"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
}


def parse(html):
    items = BeautifulSoup(html, "html.parser").select(".item")
    if not items:
        raise ValueError("无榜单内容，请检查页面或使用已附带的数据")
    for item in items:
        info = item.select_one(".bd p").get_text("|", strip=True).split("|")
        # 部分影片有多个上映日期，以右侧两段定位地区和分类。
        year, region, tags = [s.strip() for s in info[-1].rsplit("/", 2)]
        directors = re.split(r"主演|\xa0{2,}", info[0].split(":", 1)[1])[0].split("/")
        names = [
            re.sub(r"(?<=[\u4e00-\u9fff])\s+[A-Za-z].*", "", d.strip())
            for d in directors
        ]
        yield {
            "douban_id": int(item.select_one(".hd a")["href"].split("/")[-2]),
            "title": item.select_one(".title").get_text(strip=True),
            "year": int(year[:4]),
            "directors": names,
            "region": region,
            "tags": list(dict.fromkeys(tags.split())),
            "douban_score": float(item.select_one(".rating_num").text),
        }


def main(offline):
    CACHE.mkdir(exist_ok=True)
    rows = {}
    for n, name in [(0, "top"), (25, "top25"), (50, "top50")]:
        path = CACHE / (name + ".html")
        if not offline:
            if n:
                time.sleep(6)
            response = requests.get(URL + str(n), headers=HEADERS, timeout=20)
            response.raise_for_status()
            list(parse(response.content))
            path.write_bytes(response.content)
        for row in parse(path.read_bytes()):
            rows[row["douban_id"]] = row
    # 榜外条目有独立的资料快照，若已进入榜单，优先保留采集字段。
    extra_rows = json.loads((DATA / "supplement.json").read_text(encoding="utf8"))
    for row in extra_rows:
        rows.setdefault(row["douban_id"], row)
    # 依据豆瓣 ID 合并离线编辑稿，榜单顺序变化不能串片。
    edited = json.loads((DATA / "editorial.json").read_text(encoding="utf8"))
    if not set(edited).issubset({str(k) for k in rows}):
        raise ValueError("榜单已变化，请先核对编辑稿。保留原数据。")
    result = [dict(rows[int(k)], **extra) for k, extra in edited.items()]
    (DATA / "movies.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8"
    )
    print(f"{len(result)} movies cleaned")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    main(parser.parse_args().offline)
