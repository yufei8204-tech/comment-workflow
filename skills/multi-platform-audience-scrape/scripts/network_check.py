"""默认离线。仅在显式选择平台后请求相应首页的 HTTP 响应头。"""
import argparse
import http.client
import os
import ssl
import urllib.error
import urllib.request

HOMES = {
    "douyin": "https://www.douyin.com/",
    "weibo": "https://weibo.com/",
    "bili": "https://www.bilibili.com/",
    "zhihu": "https://www.zhihu.com/",
    "xhs": "https://www.xiaohongshu.com/",
    "kuaishou": "https://www.kuaishou.com/",
    "toutiao": "https://www.toutiao.com/",
    "tieba": "https://tieba.baidu.com/",
}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def status_label(code):
    if 200 <= code < 300:
        return True, f"HTTP {code}，首页有响应"
    if 300 <= code < 400:
        return True, f"HTTP {code}，首页返回重定向，未跟随"
    hint = {
        403: "访问被拒绝，停止并确认访问权限",
        405: "首页不支持 HEAD 请求，无法据此判断浏览器访问状态",
        429: "请求受限，停止访问",
        502: "网关错误，检查当前网络或服务状态",
        503: "服务暂不可用",
        504: "网关超时",
    }.get(code, "首页未正常响应")
    return False, f"HTTP {code}，{hint}"


def check_home(url):
    try:
        opener = urllib.request.build_opener(NoRedirect())
        req = urllib.request.Request(url, method="HEAD")
        with opener.open(req, timeout=8) as response:
            return status_label(response.status)
    except urllib.error.HTTPError as exc:
        exc.close()
        return status_label(exc.code)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        # 不转发原始异常文本，代理配置可能带有登录信息。
        cause = getattr(exc, "reason", exc)
        if isinstance(cause, TimeoutError):
            return False, "连接超时，请检查当前网络"
        if isinstance(cause, ssl.SSLError):
            return False, "安全连接失败，请检查证书和设备时间"
        if "Tunnel connection failed: 502" in str(cause):
            return status_label(502)
        return False, "连接失败，请检查网络与代理配置"


def platforms(raw):
    keys = list(dict.fromkeys(p.strip().lower() for p in raw.split(",")))
    if any(key not in HOMES for key in keys):
        raise argparse.ArgumentTypeError("平台须使用以下代号，多个用英文逗号分隔 " + ", ".join(HOMES))
    return keys


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--platforms", type=platforms, help="仅检查指定首页，代号 " + ", ".join(HOMES))
    args = parser.parse_args()
    present = any(v and k.lower() in {"http_proxy", "https_proxy", "all_proxy"}
                  for k, v in os.environ.items())
    print("代理环境变量", "已设置" if present else "未检测到")
    if args.platforms is None:
        print("离线检查结束，未访问任何网站。")
        return 0
    passed = True
    for name in args.platforms:
        ok, message = check_home(HOMES[name])
        print(name, message)
        passed = passed and ok
    print("仅检查首页响应，未验证登录、评论读取或自动访问权限。")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
