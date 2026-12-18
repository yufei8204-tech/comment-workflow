"""区分短暂导航、登录要求与明确的访问限制。只观察当前页，不重发请求。"""
from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit, unquote

# 对外只输出这些固定标签，不输出 URL、页面内容或服务器返回的错误原文。
VERIFY = ("请完成验证", "点击按钮开始验证", "请拖动滑块", "拖动滑块", "完成拼图",
          "安全验证", "人机验证", "请通过验证", "滑块验证", "触发验证", "请输入验证码",
          "验证码验证", "请完成安全验证", "请进行安全验证", "请完成以下验证",
          "请完成下方验证", "请完成滑块验证", "verify you are human", "captcha")
DENY = ("拒绝访问", "访问受限", "访问禁止", "禁止访问", "无权访问", "没有访问权限", "access denied")
LOGIN = ("登录已过期", "登录后继续", "登录失效", "请先登录", "请重新登录", "登录后查看",
         "登录后才能", "未登录", "请登录后", "登录状态已失效", "sign in to continue")
PROMPT = ("扫码登录", "密码登录", "验证码登录", "手机号登录", "登录或注册", "立即登录", "登录", "sign in")
LIMITS = ("操作过于频繁", "访问过于频繁", "操作频繁", "访问频繁", "休息一下")
UNCLEAR = ("请稍后再试",)
HTTP = {401: "LOGIN_REQUIRED", 403: "DENIED", 429: "HTTP_429"}
LABELS = {"LOGIN_REQUIRED": "仍需登录", "VERIFICATION": "页面要求验证", "DENIED": "访问被拒绝",
          "HTTP_429": "服务器限流", "TEMPORARY_LIMIT": "临时频率限制",
          "UNCLASSIFIED": "未分类提示", "PAGE_UNSTABLE": "页面未稳定",
          "HTTP_ERROR": "页面或接口请求失败", "RESPONSE_ERROR": "数据接口返回格式异常"}
_EXTRA = ("登录路由", "登录窗口", "验证路由", "可见验证框", "等待后仍未就绪",
          "登录迹象缺失", "响应未能解析", "需要验证", "无法判别")
RULES = set(VERIFY + DENY + LOGIN + PROMPT + LIMITS + UNCLEAR + _EXTRA)
SOURCES = {"页面路径", "可见子框", "弹窗", "页面提示", "页面状态", "主文档", "数据接口", "登录检查", "未知"}
_trace = ContextVar("access_trace", default=None)


@contextmanager
def report_transitions(reporter):
    token = _trace.set(reporter)
    try:
        yield
    finally:
        _trace.reset(token)


class RiskControlError(Exception):
    """保留 rc.1 按标记构造异常的调用方式，只允许输出已知诊断项。"""
    def __init__(self, marker, *, code=None, source="未知"):
        marker = str(marker).strip()
        match = re.fullmatch(r"HTTP ([45]\d\d)", marker)
        if match:
            code = HTTP.get(int(match[1]), "HTTP_ERROR")
            if source == "未知":
                source = "主文档"
        elif marker not in RULES:
            marker, code = "无法判别", "UNCLASSIFIED"
        elif code is None:
            code = next((c for c, choices in (("VERIFICATION", VERIFY + ("需要验证",)),
                        ("DENIED", DENY), ("LOGIN_REQUIRED", LOGIN + PROMPT),
                        ("TEMPORARY_LIMIT", LIMITS)) if marker in choices), "UNCLASSIFIED")
        self.code = code if code in LABELS else "UNCLASSIFIED"
        self.source = source if source in SOURCES else "未知"
        self.rule = marker
        super().__init__(marker)

    def summary(self):
        return f"{self.code} {LABELS[self.code]} · {self.source} · {self.rule}"


# 仅对完整路径片段判断。URL 参数、嵌套返回地址和普通锚点不参与匹配。
_LOGIN_PATH = re.compile(r"(?:^|/)(?:login|log-in|sign-in|signin)(?:\.(?:html?|php|aspx?))?(?:/|$)", re.I)
_VERIFY_PATH = re.compile(r"(?:^|/)(?:verify|captcha|redcaptcha|sec_check|security-check|verification)(?:\.(?:html?|php|aspx?))?(?:/|$)", re.I)


def _route(url):
    parts = urlsplit(url)
    paths = [unquote(parts.path)]
    if parts.fragment.startswith(("/", "!/")):
        paths.append(unquote(parts.fragment.lstrip("!").split("?", 1)[0]))
    paths = [p for p in paths if not re.match(r"^/(?:search|topic|tag)/",p,re.I)]
    if any(_VERIFY_PATH.search(p) for p in paths):
        return "verify"
    if any(_LOGIN_PATH.search(p) for p in paths):
        return "login"
    return ""


# 只读取可见弹窗、系统提示及简短阻断页。剔除正文、评论区、导航栏和隐藏组件。
_SCREEN = r"""() => {
  const visible = el => {
    const r=el.getBoundingClientRect(), s=getComputedStyle(el);
    if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.right <= 0 ||
        r.top >= innerHeight || r.left >= innerWidth || s.display==='none' ||
        s.visibility==='hidden' || +s.opacity===0) return false;
    return !el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true});
  };
  if (!document.body) return null;
  const content='article, [role="article"], [data-comment-id], [class*="comment-item"], [class*="feed-item"], [data-post-id]';
  const dialogs='dialog[open], [role="alertdialog"], [role="dialog"], [aria-modal="true"], [class*="modal" i], [class*="login-mask" i], [class*="login-dialog" i], [class*="login-popup" i], [class*="verify-dialog" i], [class*="captcha" i]';
  const boxes=[];
  for (const el of document.querySelectorAll(dialogs+', [role="alert"]')) {
    if (!visible(el) || el.closest(content)) continue;
    const r=el.getBoundingClientRect(), style=getComputedStyle(el);
    const modal=el.matches('dialog[open],[role="alertdialog"],[aria-modal="true"]') ||
      ((style.position==='fixed'||style.position==='absolute'||el.matches('[role="dialog"]')) &&
         r.left < innerWidth/2 && r.right > innerWidth/2 && r.top < innerHeight/2 && r.bottom > innerHeight/2);
    const txt=(el.innerText||'').trim();
    if (txt && txt.length<=1200) boxes.push([txt,modal]);
    if (boxes.length>=12) break;
  }
  const frames=Array.from(document.querySelectorAll('iframe[src]')).filter(el=>{
    if(!visible(el))return false;
    const r=el.getBoundingClientRect();
    return r.width>=100 && r.height>=50;
  }).map(el=>el.src.split('?')[0].split('#')[0]).slice(0,16);
  const hasContent=Array.from(document.querySelectorAll(content)).some(visible);
  let short='';
  if(!hasContent) {
    const txt=(document.body.innerText||'').trim();
    if(txt.length<=320) short=txt;
  }
  return {boxes,frames,short};
}"""


def _message(text, modal, source):
    # 弹窗内查固定提示，普通页面只接受提示开头，避免帖子或评论转述导致整站停止。
    text = text.strip().lower()
    lines = [s.strip() for s in re.split(r"[\r\n，,。！!]", text) if s.strip()]
    if not lines:
        return None
    def match(choices):
        if source == "弹窗":
            return next((x for x in choices if x in text), "")
        return next((x for x in choices if any(
            s == x or s.startswith(x) and (s[len(x):].startswith((" ", ":", "：", "…", "、"))
                                          or s.startswith(("登录后才能", "请登录后")))
            for s in lines[:3])), "")
    for code, choices in (("VERIFICATION", VERIFY), ("DENIED", DENY),
                          ("LOGIN_REQUIRED", LOGIN), ("TEMPORARY_LIMIT", LIMITS),
                          ("UNCLASSIFIED", UNCLEAR)):
        marker = match(choices)
        if marker:
            # “登录后查看更多”一类内联引导不等于阻断式登录弹窗。
            if code == "LOGIN_REQUIRED" and not modal and marker in ("登录后查看", "登录后继续", "未登录"):
                if len(lines)>1 or text != marker:
                    continue
            return RiskControlError(marker, code=code, source=source)
    if modal:
        marker = match(PROMPT[:-2]) or next((x for x in PROMPT[-2:] if x in lines), "")
        if marker:
            return RiskControlError(marker, code="LOGIN_REQUIRED", source=source)
    return None


def _probe(page):
    pending_http = getattr(page, "_workflow_http_issue", None)
    if isinstance(pending_http, RiskControlError):
        return pending_http
    try:
        route = _route(page.url)
        if route == "verify":
            return RiskControlError("验证路由", code="VERIFICATION", source="页面路径")
        if hasattr(page, "evaluate"):
            screen = page.evaluate(_SCREEN)
        else:
            screen = dict(boxes=[], frames=[], short=page.inner_text("body", timeout=1200)[:320])
        if not screen:
            raise ValueError
        for src in screen["frames"]:
            if _route(src) == "verify" or (urlsplit(src).hostname or "").split(".")[0] in ("captcha", "redcaptcha"):
                return RiskControlError("可见验证框", code="VERIFICATION", source="可见子框")
        hits = [_message(text, modal, "弹窗") for text, modal in screen["boxes"]]
        hits.append(_message(screen["short"], False, "页面提示"))
        for code in ("VERIFICATION", "DENIED", "LOGIN_REQUIRED", "TEMPORARY_LIMIT", "UNCLASSIFIED"):
            for hit in hits:
                if hit and hit.code == code:
                    return hit
        if route == "login":
            return RiskControlError("登录路由", code="LOGIN_REQUIRED", source="页面路径")
    except Exception:
        return RiskControlError("等待后仍未就绪", code="PAGE_UNSTABLE", source="页面状态")
    return None


def detect_risk(page):
    """供兼容调用者获取单次观察结果。采集入口应使用 check_risk 等待正常跳转。"""
    hit = _probe(page)
    return hit.rule if hit else None


def check_risk(page):
    """只等页面自然跳转，期间不点击、不刷新、不重新请求。明确的验证和拒绝立即上报。"""
    first = _probe(page)
    if first is None:
        return
    if first.code not in ("LOGIN_REQUIRED", "PAGE_UNSTABLE") or first.source in ("主文档", "数据接口"):
        raise first
    hit = first
    for _ in range(20):
        try:
            page.wait_for_timeout(250)
        except Exception:
            raise hit from None
        hit = _probe(page)
        if hit is None:
            notify = _trace.get()
            if notify:
                notify(first)
            return
        if hit.code not in ("LOGIN_REQUIRED", "PAGE_UNSTABLE") or hit.source in ("主文档", "数据接口"):
            raise hit
    raise hit


def _record_http(page, status, source):
    if status in (401, 403, 429) or 500 <= status < 600:
        previous = getattr(page, "_workflow_http_issue", None)
        if previous is None or previous.code == "HTTP_ERROR":
            page._workflow_http_issue = RiskControlError(f"HTTP {status}", source=source)
        return True
    return False


def task_page(browser):
    """只监听任务页的主文档，子资源加载失败不影响该平台。"""
    page = browser.contexts[0].new_page()
    def main_response(resp):
        if resp.status < 400:
            return
        req = resp.request
        if req.resource_type == "document" and req.frame == page.main_frame:
            _record_http(page, resp.status, "主文档")
    page.on("response", main_response)
    return page


def data_response_blocked(page, resp):
    """由适配器确认匹配目标数据接口后调用。回调内仅记录，在主流程中暂停。"""
    if resp.request.method == "OPTIONS":
        return False
    return _record_http(page, resp.status, "数据接口")


def navigate(page, url, *, wait_until="domcontentloaded", timeout=60000):
    if isinstance(getattr(page, "_workflow_http_issue", None), RiskControlError):
        raise page._workflow_http_issue
    try:
        response = page.goto(url, wait_until=wait_until, timeout=timeout)
    except Exception:
        if isinstance(getattr(page, "_workflow_http_issue", None), RiskControlError):
            raise page._workflow_http_issue from None
        raise
    if response is not None:
        _record_http(page, response.status, "主文档")
    check_risk(page)
