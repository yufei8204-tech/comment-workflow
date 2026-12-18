"""八个平台的适配器：搜索列表 + 评论分页。"""

from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any

from page_checks import task_page, navigate, data_response_blocked
from engine import Capturer, esc, scroll, check_risk, RiskControlError

UA = {}


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()

_METRIC_TITLE_RE = re.compile(r"^\s*[\d.,]+\s*[万亿wW]?\s+[\d.,]+\s+\d{1,2}:\d{2}(?::\d{2})?\s*$")


def _looks_like_metric_title(text: str) -> bool:
    """识别被误取成「播放量 弹幕数 时长」的 B 站标题（如 4.5万 3 05:43）。"""
    return bool(_METRIC_TITLE_RE.match((text or "").strip()))


# ---------------------------------------------------------------- 微博
def weibo_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    items: dict[str, dict] = {}
    try:
        for page_no in range(1, 4):
            url = f"https://s.weibo.com/weibo?q={urllib.parse.quote(keyword)}&page={page_no}"
            navigate(page, url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(2500)
            check_risk(page)
            cards = page.eval_on_selector_all(
                ".card-wrap",
                """els => els.map(el => {
                    const mid = el.getAttribute('mid') || '';
                    const txt = (el.innerText || '').replace(/\\s+/g, ' ').slice(0, 300);
                    const nick = (el.querySelector('.name') || {}).innerText || '';
                    const link = (el.querySelector('a[href*="/status/"]') || {}).href || '';
                    return {mid, txt, nick, link};
                })""",
            )
            for card in cards:
                mid = str(card.get("mid") or "").strip()
                if not mid or mid in items:
                    continue
                items[mid] = {
                    "item_id": mid,
                    "title": _clean(card.get("txt", ""))[:200],
                    "author": _clean(card.get("nick", "")),
                    "url": card.get("link") or f"https://m.weibo.cn/detail/{mid}",
                }
                if len(items) >= limit:
                    break
            if len(items) >= limit:
                break
        check_risk(page)
    finally:
        page.close()
    return list(items.values())


def _comment_list(payload: dict) -> list:
    for key in ("data", "comments"):
        val = payload.get(key)
        if isinstance(val, list):
            return val
        if isinstance(val, dict):
            for inner in ("data", "comments", "list"):
                if isinstance(val.get(inner), list):
                    return val[inner]
    return []


def weibo_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"(buildComments|comments/hotflow)")
    out: list[dict] = []
    try:
        url = item.get("url") or ""
        if not url or ("m.weibo.cn" not in url and "/status/" not in url):
            url = f"https://m.weibo.cn/detail/{item['item_id']}"
        navigate(page, url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        check_risk(page)
        for _ in range(5):
            if len(out) >= max_comments:
                break
            scroll(page, 1, step=900)
            for payload in cap.drain():
                for c in _comment_list(payload):
                    if not isinstance(c, dict):
                        continue
                    user = c.get("user") or {}
                    out.append(
                        {
                            "comment_id": str(c.get("id") or c.get("idstr") or ""),
                            "text": _clean(c.get("text_raw") or c.get("text") or ""),
                            "nickname": _clean(user.get("screen_name", "")),
                            "likes": c.get("like_counts") or c.get("like_count") or 0,
                            "ip": str(c.get("source", ""))[:20],
                            "time": str(c.get("created_at", "")),
                            "raw": {},
                        }
                    )
                    if len(out) >= max_comments:
                        break
                if len(out) >= max_comments:
                    break
        check_risk(page)
    finally:
        page.close()
    return out


# ---------------------------------------------------------------- 知乎
def zhihu_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"/api/v4/search_v3")
    items: dict[str, dict] = {}
    try:
        for offset in (0, 20, 40):
            url = f"https://www.zhihu.com/search?type=content&q={urllib.parse.quote(keyword)}&offset={offset}"
            navigate(page, url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(4000)
            check_risk(page)
            scroll(page, 2)
            for payload in cap.drain():
                for entry in payload.get("data") or []:
                    obj = entry.get("object") if isinstance(entry, dict) else None
                    if not isinstance(obj, dict):
                        continue
                    otype = obj.get("type", "")
                    oid = str(obj.get("id") or "")
                    if not oid:
                        continue
                    if otype == "answer":
                        title = _clean(obj.get("question", {}).get("name", ""))
                        url_item = f"https://www.zhihu.com/answer/{oid}"
                    elif otype in ("article", "wiki"):
                        title = _clean(obj.get("title", ""))
                        url_item = f"https://zhuanlan.zhihu.com/p/{oid}"
                    elif otype == "question":
                        title = _clean(obj.get("name", ""))
                        url_item = f"https://www.zhihu.com/question/{oid}"
                    else:
                        continue
                    key = f"{otype}:{oid}"
                    if key in items:
                        continue
                    items[key] = {
                        "item_id": key,
                        "title": title[:160],
                        "author": _clean((obj.get("author") or {}).get("name", "")),
                        "url": url_item,
                        "type": otype,
                        "raw_id": oid,
                    }
                    if len(items) >= limit:
                        break
            if len(items) >= limit:
                break
        check_risk(page)
    finally:
        page.close()
    return list(items.values())


def zhihu_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"/api/v4/comment_v5/.*/root_comment")
    out: list[dict] = []
    seen: set[str] = set()
    try:
        navigate(page, item["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        check_risk(page)
        for text in ("评论", "查看全部评论", "条评论"):
            try:
                page.get_by_text(text, exact=False).first.click(timeout=2500)
                page.wait_for_timeout(2500)
                break
            except RiskControlError:
                raise
            except Exception:
                continue
        try:
            page.evaluate("window.scrollTo(0, Math.min(document.body.scrollHeight, 24000))")
            page.wait_for_timeout(1800)
        except RiskControlError:
            raise
        except Exception:
            pass
        for _ in range(9):
            if len(out) >= max_comments:
                break
            scroll(page, 1, step=1100)
            for payload in cap.drain():
                for c in payload.get("data") or []:
                    if not isinstance(c, dict):
                        continue
                    cid = str(c.get("id") or "")
                    if not cid or cid in seen:
                        continue
                    seen.add(cid)
                    author = c.get("author") or {}
                    out.append(
                        {
                            "comment_id": cid,
                            "text": _clean(c.get("content", "")),
                            "nickname": _clean(author.get("name", "")),
                            "likes": c.get("like_count", 0),
                            "ip": c.get("ip_info", ""),
                            "time": str(c.get("created_time", "")),
                            "raw": {},
                        }
                    )
                    if len(out) >= max_comments:
                        break
        check_risk(page)
    finally:
        page.close()
    return out

# ---------------------------------------------------------------- 小红书
def xhs_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    items: dict[str, dict] = {}
    try:
        url = f"https://www.xiaohongshu.com/search_result?keyword={urllib.parse.quote(keyword)}&source=web_search_result_notes"
        navigate(page, url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        check_risk(page)
        scroll(page, 2, step=1400)
        search_url = page.url
        total_cards = page.locator("section.note-item").count()
        for idx in range(min(total_cards, limit * 2)):
            if len(items) >= limit:
                break
            try:
                card = page.locator("section.note-item").nth(idx)
                card.scroll_into_view_if_needed(timeout=3000)
                card.click(timeout=4000)
                page.wait_for_timeout(2500)
                check_risk(page)
                cur = page.url
                m = re.search(r"/explore/([0-9a-f]{16,})", cur)
                if m:
                    nid = m.group(1)
                    if nid not in items:
                        desc = page.evaluate(
                            "() => ((document.querySelector('#detail-desc')||{}).innerText||'').slice(0,160)"
                        )
                        items[nid] = {
                            "item_id": nid,
                            "title": _clean(desc),
                            "author": "",
                            "url": cur,
                        }
                navigate(page, search_url, wait_until="domcontentloaded", timeout=45000)
                page.wait_for_timeout(2500)
                check_risk(page)
                scroll(page, 1, step=1200)
                search_url = page.url
            except RiskControlError:
                raise
            except Exception:
                try:
                    navigate(page, search_url, wait_until="domcontentloaded", timeout=45000)
                    page.wait_for_timeout(2000)
                    check_risk(page)
                except RiskControlError:
                    raise
                except Exception:
                    break
                continue
        check_risk(page)
    finally:
        page.close()
    return list(items.values())


def xhs_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"/api/sns/web/v[12]/comment/page")
    out: list[dict] = []
    seen: set[str] = set()
    try:
        navigate(page, item["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4500)
        check_risk(page)
        for _ in range(7):
            if len(out) >= max_comments:
                break
            scroll(page, 1, step=900, x=1400, y=520)
            for payload in cap.drain():
                data = payload.get("data") or {}
                for c in data.get("comments") or []:
                    cid = str(c.get("id") or "")
                    if not cid or cid in seen:
                        continue
                    seen.add(cid)
                    user = c.get("user_info") or c.get("user") or {}
                    out.append(
                        {
                            "comment_id": cid,
                            "text": _clean(c.get("content", "")),
                            "nickname": _clean(user.get("nickname", "")),
                            "likes": c.get("like_count", 0),
                            "ip": c.get("ip_location", ""),
                            "time": str(c.get("create_time", "")),
                            "raw": {},
                        }
                    )
                    if len(out) >= max_comments:
                        break
                if len(out) >= max_comments:
                    break
        check_risk(page)
    finally:
        page.close()
    return out


# ---------------------------------------------------------------- B站
def bili_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    items: dict[str, dict] = {}
    try:
        url = f"https://search.bilibili.com/all?keyword={urllib.parse.quote(keyword)}"
        navigate(page, url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)
        check_risk(page)
        for _ in range(3):
            scroll(page, 2, step=1400)
            cards = page.eval_on_selector_all(
                ".bili-video-card",
                """els => els.map(el => {
                    const a = el.querySelector("a[href*='video/BV']");
                    const h = el.querySelector('h3.bili-video-card__info--tit, h3');
                    const au = el.querySelector('.bili-video-card__info--author, .bili-video-card__info--author a, .bili-video-card__info--author-name');
                    return {
                      href: a ? a.href : '',
                      txt: h ? ((h.getAttribute('title') || h.innerText || '').replace(/\\s+/g, ' ').slice(0, 160)) : '',
                      author: au ? (au.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 80) : ''
                    };
                })""",
            )
            for card in cards:
                href = card.get("href") or ""
                m = re.search(r"(BV[0-9A-Za-z]{10})", href)
                if not m:
                    continue
                bv = m.group(1)
                if bv in items:
                    continue
                title = _clean(card.get("txt", ""))
                if not title or _looks_like_metric_title(title):
                    continue
                items[bv] = {
                    "item_id": bv,
                    "title": title[:160],
                    "author": _clean(card.get("author", "")),
                    "url": f"https://www.bilibili.com/video/{bv}",
                }
                if len(items) >= limit:
                    break
            if len(items) >= limit:
                break
        check_risk(page)
    finally:
        page.close()
    return list(items.values())


def bili_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"/x/v2/reply(/wbi)?/main")
    out: list[dict] = []
    try:
        navigate(page, item["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3500)
        check_risk(page)
        scroll(page, 6, step=1300)
        for payload in cap.drain():
            replies = payload.get("data", {}).get("replies") or payload.get("replies") or []
            for c in replies:
                member = c.get("member") or {}
                content = c.get("content") or {}
                out.append(
                    {
                        "comment_id": str(c.get("rpid_str") or c.get("rpid") or ""),
                        "text": _clean(content.get("message", "")),
                        "nickname": _clean(member.get("uname", "")),
                        "likes": c.get("like", 0),
                        "ip": c.get("reply_control", {}).get("location", ""),
                        "time": str(c.get("ctime", "")),
                        "raw": {},
                    }
                )
                if len(out) >= max_comments:
                    break
            if len(out) >= max_comments:
                break
        check_risk(page)
    finally:
        page.close()
    return out


# ---------------------------------------------------------------- 抖音
def douyin_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"/aweme/v1/web/(general/search|search/item)")
    items: dict[str, dict] = {}
    try:
        url = f"https://www.douyin.com/search/{urllib.parse.quote(keyword)}?type=general"
        navigate(page, url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)
        check_risk(page)
        for _ in range(3):
            scroll(page, 2, step=1500)
            for payload in cap.drain():
                for entry in payload.get("data") or []:
                    info = entry.get("aweme_info") or {}
                    vid = str(info.get("aweme_id") or "")
                    if len(vid) < 15 or vid in items:
                        continue
                    items[vid] = {
                        "item_id": vid,
                        "title": _clean(info.get("desc", ""))[:160],
                        "author": _clean((info.get("author") or {}).get("nickname", "")),
                        "url": f"https://www.douyin.com/video/{vid}",
                    }
                    if len(items) >= limit:
                        break
            if len(items) >= limit:
                break
        check_risk(page)
    finally:
        page.close()
    return list(items.values())


def douyin_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    cap = Capturer(page, r"/aweme/v1/web/comment/list/")
    out: list[dict] = []
    try:
        navigate(page, item["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4500)
        check_risk(page)
        scroll(page, 7, step=1500)
        for payload in cap.drain():
            for c in payload.get("comments") or []:
                user = c.get("user") or {}
                out.append(
                    {
                        "comment_id": str(c.get("cid", "")),
                        "text": _clean(c.get("text", "")),
                        "nickname": _clean(user.get("nickname", "")),
                        "likes": c.get("digg_count", 0),
                        "ip": c.get("ip_label", ""),
                        "time": str(c.get("create_time", "")),
                        "raw": {},
                    }
                )
                if len(out) >= max_comments:
                    break
            if len(out) >= max_comments:
                break
        check_risk(page)
    finally:
        page.close()
    return out


# ---------------------------------------------------------------- 快手
def kuaishou_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    items: dict[str, dict] = {}
    payloads: list[dict] = []

    def _on_resp(resp: Any) -> None:
        try:
            if "/rest/v/search/feed" in urllib.parse.urlsplit(resp.url).path:
                if data_response_blocked(page, resp):
                    return
                payloads.append(resp.json())
        except RiskControlError:
            raise
        except Exception:
            return

    page.on("response", _on_resp)
    try:
        url = "https://www.kuaishou.com/search/video?searchKey=" + urllib.parse.quote(keyword)
        navigate(page, url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        check_risk(page)
        for _ in range(5):
            while payloads:
                pl = payloads.pop(0)
                for f in pl.get("feeds") or []:
                    p = f.get("photo") or {}
                    vid = str(p.get("id") or "")
                    if not vid or vid in items:
                        continue
                    items[vid] = {
                        "item_id": vid,
                        "title": _clean(p.get("caption", ""))[:200],
                        "author": _clean((f.get("author") or {}).get("name", "")),
                        "url": f"https://www.kuaishou.com/short-video/{vid}",
                    }
            if len(items) >= limit:
                break
            check_risk(page)
            page.mouse.wheel(0, 2400)
            page.wait_for_timeout(1200)
        check_risk(page)
    finally:
        page.close()
    return list(items.values())[:limit]


def kuaishou_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    out: list[dict] = []
    seen: set[str] = set()

    def _on_resp(resp: Any) -> None:
        try:
            if "/graphql" not in urllib.parse.urlsplit(resp.url).path:
                return
            if "visionCommentList" in (resp.request.post_data or "") and data_response_blocked(page, resp):
                return
            data = resp.json()
        except RiskControlError:
            raise
        except Exception:
            return
        vc = (data.get("data") or {}).get("visionCommentList")
        if not vc:
            return
        for c in vc.get("rootCommentsV2") or []:
            cid = str(c.get("commentId") or "")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            try:
                likes = int(str(c.get("likedCount") or 0).replace(",", ""))
            except RiskControlError:
                raise
            except Exception:
                likes = 0
            out.append({
                "comment_id": cid,
                "text": _clean(c.get("content", "")),
                "nickname": _clean(c.get("authorName", "")),
                "likes": likes,
                "ip": "",
                "time": str(c.get("timestamp") or ""),
                "raw": {},
            })
            if len(out) >= max_comments:
                break

    page.on("response", _on_resp)
    try:
        navigate(page, item["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(5000)
        check_risk(page)
        for _ in range(6):
            if len(out) >= max_comments:
                break
            check_risk(page)
            page.mouse.wheel(0, 1500)
            page.wait_for_timeout(1200)
        check_risk(page)
    finally:
        page.close()
    return out[:max_comments]


# ---------------------------------------------------------------- 今日头条
def _toutiao_decode(href: str) -> str:
    if "sou.toutiao.com/search/jump" not in href:
        return href
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("url", [""])[0]
        for _ in range(2):
            if "sou.toutiao.com/search/jump" in q:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(q).query).get("url", [""])[0]
        return q or href
    except RiskControlError:
        raise
    except Exception:
        return href


def _toutiao_kw_match(title: str, keyword: str) -> bool:
    toks = [x for x in keyword.split() if x]
    if any(t in title for t in toks):
        return True
    return any(len(t) >= 2 and t[:2] in title for t in toks)


def toutiao_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    items: dict[str, dict] = {}
    try:
        for pd in ("information", "weitoutiao", "synthesis"):
            if len(items) >= limit:
                break
            url = ("https://so.toutiao.com/search/?dvpf=pc&keyword=" + urllib.parse.quote(keyword)
                   + "&pd=" + pd)
            try:
                navigate(page, url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3500)
                check_risk(page)
                page.mouse.wheel(0, 1600)
                page.wait_for_timeout(1000)
            except RiskControlError:
                raise
            except Exception:
                continue
            links = page.eval_on_selector_all(
                "a",
                """els => els.filter(e => (e.innerText || '').trim().length >= 8)
                       .map(e => ({href: e.href, txt: (e.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 160)}))""",
            )
            for lk in links:
                href = _toutiao_decode(str(lk.get("href") or ""))
                title = _clean(str(lk.get("txt") or ""))
                m = re.search(r"toutiao\.com/(?:article/|video/|w/|a)(\d{8,})", href)
                if not m:
                    continue
                iid = m.group(1)
                if iid in items:
                    continue
                if pd == "synthesis" and not _toutiao_kw_match(title, keyword):
                    continue
                items[iid] = {
                    "item_id": iid,
                    "title": title[:200],
                    "author": "",
                    "url": href.split("?")[0] if "/a" not in href else href,
                }
                if len(items) >= limit:
                    break
        check_risk(page)
    finally:
        page.close()
    return list(items.values())[:limit]


def toutiao_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    page = task_page(browser)
    out: list[dict] = []
    seen: set[str] = set()

    def _on_resp(resp: Any) -> None:
        try:
            if "tab_comments" not in urllib.parse.urlsplit(resp.url).path:
                return
            if data_response_blocked(page, resp):
                return
            data = resp.json()
        except RiskControlError:
            raise
        except Exception:
            return
        for row in data.get("data") or []:
            c = row.get("comment") if isinstance(row, dict) else None
            if not isinstance(c, dict):
                continue
            cid = str(c.get("id_str") or c.get("id") or "")
            if not cid or cid in seen:
                continue
            seen.add(cid)
            out.append({
                "comment_id": cid,
                "text": _clean(c.get("text", "")),
                "nickname": _clean(c.get("user_name", "")),
                "likes": int(c.get("digg_count") or 0),
                "ip": str(c.get("publish_loc_info") or ""),
                "time": str(c.get("create_time") or ""),
                "raw": {},
            })
            if len(out) >= max_comments:
                break

    page.on("response", _on_resp)
    try:
        try:
            navigate(page, item["url"], wait_until="commit", timeout=30000)
        except RiskControlError:
            raise
        except Exception:
            if page.url == "about:blank":
                raise
        page.wait_for_timeout(5000)
        check_risk(page)
        for _ in range(4):
            if len(out) >= max_comments:
                break
            try:
                check_risk(page)
                page.mouse.wheel(0, 1400)
            except RiskControlError:
                raise
            except Exception:
                break
            page.wait_for_timeout(1200)
        check_risk(page)
    finally:
        page.close()
    return out[:max_comments]


# ---------------------------------------------------------------- 百度贴吧
def tieba_search(browser: Any, keyword: str, limit: int) -> list[dict]:
    page = task_page(browser)
    items: dict[str, dict] = {}
    try:
        url = "https://tieba.baidu.com/f/search/res?ie=utf-8&qw=" + urllib.parse.quote(keyword)
        navigate(page, url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3000)
        check_risk(page)
        for _ in range(2):
            check_risk(page)
            page.mouse.wheel(0, 1800)
            page.wait_for_timeout(1000)
        cards = page.evaluate(
            """() => {
                const out = {};
                const anchors = [...document.querySelectorAll('a[href*="/p/"]')];
                for (const a of anchors) {
                    const m = (a.href || '').match(/\\/p\\/(\\d+)/);
                    if (!m) continue;
                    const tid = m[1];
                    let root = a;
                    for (let i = 0; i < 8 && root; i++) {
                        if (/threadcard|thread-content|thread-list/i.test(String(root.className || ''))) break;
                        root = root.parentElement;
                    }
                    const txt = (root ? (root.innerText || '') : (a.innerText || '')).slice(0, 600);
                    if (!out[tid] || txt.length > out[tid].txt.length) out[tid] = {tid: tid, txt: txt};
                }
                return Object.values(out);
            }"""
        )
        for c in cards[:limit]:
            tid = str(c.get("tid") or "")
            if not tid:
                continue
            items[tid] = {
                "item_id": tid,
                "title": _clean(c.get("txt", ""))[:200],
                "author": "",
                "url": f"https://tieba.baidu.com/p/{tid}",
            }
        check_risk(page)
    finally:
        page.close()
    return list(items.values())[:limit]


def tieba_comments(browser: Any, item: dict, max_comments: int) -> list[dict]:
    import hashlib

    page = task_page(browser)
    out: list[dict] = []
    seen: set[str] = set()
    try:
        navigate(page, item["url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        check_risk(page)
        for round_no in range(3):
            if len(out) >= max_comments:
                break
            rows = page.evaluate(
                """() => [...document.querySelectorAll('.pb-comment-item')].map(e => ({
                    id: e.getAttribute('data-id') || '',
                    text: (e.querySelector('.pb-rich-text') || {}).innerText || '',
                    desc: (e.querySelector('.comment-desc-left') || {}).innerText || '',
                    author: (e.querySelector('.name-info') || {}).innerText || '',
                    all: (e.innerText || '').slice(0, 500)
                }))"""
            )
            for r in rows:
                tx = _clean(r.get("text") or "")
                if not tx:
                    continue
                cid = str(r.get("id") or "")
                if not cid:
                    cid = hashlib.md5((tx + str(r.get("desc", ""))).encode("utf-8")).hexdigest()[:16]
                if cid in seen:
                    continue
                seen.add(cid)
                desc_lines = [x.strip() for x in str(r.get("desc") or "").splitlines() if x.strip()]
                when = ""
                where = ""
                for j, ln in enumerate(desc_lines):
                    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})", ln)
                    if m:
                        when = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
                        if j + 1 < len(desc_lines):
                            where = desc_lines[j + 1]
                        break
                author = _clean(r.get("author") or "").splitlines()[0] if r.get("author") else ""
                out.append({
                    "comment_id": cid,
                    "text": tx,
                    "nickname": author[:40],
                    "likes": 0,
                    "ip": where[:20],
                    "time": when,
                    "raw": {},
                })
                if len(out) >= max_comments:
                    break
            check_risk(page)
            page.mouse.wheel(0, 1600)
            page.wait_for_timeout(1200)
        check_risk(page)
    finally:
        page.close()
    return out[:max_comments]



ADAPTERS = {
    "douyin": (douyin_search, douyin_comments),
    "weibo": (weibo_search, weibo_comments),
    "zhihu": (zhihu_search, zhihu_comments),
    "xhs": (xhs_search, xhs_comments),
    "bili": (bili_search, bili_comments),
    "kuaishou": (kuaishou_search, kuaishou_comments),
    "toutiao": (toutiao_search, toutiao_comments),
    "tieba": (tieba_search, tieba_comments),
}