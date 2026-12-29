"""
上海交通大学研究生选课（yjsxk）自动抢课脚本。

用法示例：
  # 1) 先列出搜索结果，确认课程实际的 KCMC / BJDM 字段（强烈建议先跑一次）
  python course.py -s <GS_SESSIONID> -w CS7320 --list

  # 2) 按班级代码精准抢课（推荐）
  python course.py -s <GS_SESSIONID> -w CS7320 -c CS7320-03300-M01

  # 3) 按课程名称关键词抢课（若匹配到多个教学班会列出候选）
  python course.py -s <GS_SESSIONID> -w 金融服务计算 -n CS7320-金融服务计算

  # 4) 兼容原来的按索引方式
  python course.py -s <GS_SESSIONID> -w CS7320 -i 0

参数获取方法：
  GS_SESSIONID：浏览器登录 https://yjsxk.sjtu.edu.cn 后按 F12 -> 应用(Application)
      -> 存储(Storage) -> Cookie -> https://yjsxk.sjtu.edu.cn，复制 GS_SESSIONID 的值。
  -w：选课页面搜索框里输入的关键词，比如 “CS7320” 或 “金融服务计算”。
  -c/-n/-i：先用 --list 打印搜索结果，从输出里直接复制 BJDM 或 KCMC。

说明：每轮循环都会重新查询列表并按 BJDM 定位课程，因此搜索结果的顺序/索引变化不会影响抢课。
"""

# python3 course_auto.py -s ***** -w CS7320 -i 0
import re
import sys
from argparse import ArgumentParser
from datetime import datetime, timedelta, timezone
from time import sleep

import requests

url = "https://yjsxk.sjtu.edu.cn/yjsxkapp/sys/xsxkapp/xsxkCourse/choiceCourse.do?_="
check_url = (
    "https://yjsxk.sjtu.edu.cn/yjsxkapp/sys/xsxkapp/xsxkCourse/loadJhnCourseInfo.do?_="
)
public_info_url = (
    "https://yjsxk.sjtu.edu.cn/yjsxkapp/sys/xsxkapp/xsxkHome/loadPublicInfo_course.do"
)
headers = {
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Connection": "keep-alive",
    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
    "Origin": "https://yjsxk.sjtu.edu.cn",
    "Referer": "https://yjsxk.sjtu.edu.cn/yjsxkapp/sys/xsxkapp/course.html",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36 Edg/138.0.0.0",
}

parser = ArgumentParser()
parser.add_argument(
    "-s",
    "--sessionid",
    type=str,
    required=True,
    help="浏览器 Cookie 中 GS_SESSIONID 的值",
)
parser.add_argument(
    "-w",
    "--word",
    type=str,
    required=True,
    help="搜索课程的关键词，例如 CS7320 或 金融服务计算",
)
target = parser.add_mutually_exclusive_group(required=False)
target.add_argument(
    "-c",
    "--class-code",
    type=str,
    help="班级代码 BJDM（如 CS7320-03300-M01），推荐使用",
)
target.add_argument(
    "-n",
    "--name",
    type=str,
    help="课程名称 KCMC 包含的关键词（如 CS7320-金融服务计算）",
)
target.add_argument("-i", "--index", type=int, help="课程在查询结果中的索引，从 0 开始")
parser.add_argument("--pages", type=int, default=5, help="最多查询几页搜索结果，默认 5")
parser.add_argument("--page-size", type=int, default=10, help="每页结果数，默认 10")
parser.add_argument(
    "--interval",
    type=float,
    default=60,
    help="轮询间隔（秒），默认 60（每隔 60 秒尝试一次）",
)
parser.add_argument("--list", action="store_true", help="只打印搜索结果并退出，不抢课")
args = parser.parse_args()

if (
    not args.list
    and args.class_code is None
    and args.name is None
    and args.index is None
):
    parser.error(
        "未指定抢课目标：请使用 -c 班级代码 / -n 课程名 / -i 索引（只想查看结果请加 --list）"
    )

cookies = {
    "EMAP_LANG": "zh",
    "GS_SESSIONID": args.sessionid,
    "GS_LTYPE": "sso",
}

BEIJING_TZ = timezone(timedelta(hours=8))

# 关键时间点（当天）
_T_095930 = 9 * 3600 + 59 * 60 + 38
_T_095955 = 9 * 3600 + 59 * 60 + 55


def beijing_now_str() -> str:
    """当前北京时间（HH:MM:SS），用于日志打印。"""
    return datetime.now(BEIJING_TZ).strftime("%H:%M:%S")


def poll_interval() -> float:
    """按北京时间动态决定轮询间隔（秒）。

    - 09:59:30 之前：5 秒
    - 09:59:30 ~ 09:59:55：3 秒
    - 09:59:55 之后：1 秒
    """
    now = datetime.now(BEIJING_TZ)
    seconds = now.hour * 3600 + now.minute * 60 + now.second
    if seconds < _T_095930:
        return 5
    if seconds < _T_095955:
        return 2.5
    return 1


def normalize(text) -> str:
    """大写 + 去空白 + 去全角/半角括号，便于宽松匹配。"""
    return re.sub(r"[\s（）()]", "", str(text or "")).upper()


def candidate_keys(raw: str):
    """把用户输入拆成若干候选匹配串。

    兼容直接粘贴 “CS7320-金融服务计算（CS7320-03300-M01）” 这类带括号的显示文本，
    会同时尝试整串和括号内的各部分。
    """
    keys = []
    for part in [raw] + re.split(r"[（）()]", raw):
        key = normalize(part)
        if key and key not in keys:
            keys.append(key)
    return keys


def describe_course(course: dict, idx=None) -> str:
    dqrs, kxrs = course.get("DQRS"), course.get("KXRS")
    try:
        remain = max(int(kxrs) - int(dqrs), 0)
    except (TypeError, ValueError):
        remain = "?"
    prefix = f"[{idx}] " if idx is not None else ""
    return (
        f"{prefix}KCMC={course.get('KCMC')} | BJDM={course.get('BJDM')} | "
        f"当前人数(DQRS)={dqrs} | 容量/可选(KXRS)={kxrs} | 剩余={remain}"
    )


def refresh_csrf():
    try:
        return (
            requests.get(public_info_url, headers=headers, cookies=cookies, timeout=15)
            .json()
            .get("csrfToken")
        )
    except Exception as exc:
        print(f"获取 csrfToken 异常：{type(exc).__name__}: {exc}")
        return None


def query_courses():
    """按关键词分页查询课程列表，返回 (datas, error)。"""
    datas = []
    try:
        for page in range(1, args.pages + 1):
            data_query = {
                "query_keyword": args.word,
                "pageSize": str(args.page_size),
                "pageIndex": str(page),
            }
            resp = requests.post(
                check_url, headers=headers, cookies=cookies, data=data_query, timeout=15
            ).json()
            page_datas = resp.get("datas")
            if page_datas is None:
                msg = resp.get("msg") or resp
                return None, f"接口未返回课程列表（GS_SESSIONID 可能已过期）：{msg}"
            if not page_datas:
                break
            datas.extend(page_datas)
            if len(page_datas) < args.page_size:
                break
    except requests.RequestException as exc:
        return None, f"网络请求失败：{type(exc).__name__}: {exc}"
    except ValueError as exc:
        return None, f"响应不是合法 JSON：{exc}"
    return datas, ""


def match_target(datas):
    """根据 -c/-n/-i 定位目标课程；匹配失败返回 None 并打印候选列表。"""
    if args.index is not None:
        return datas[args.index] if 0 <= args.index < len(datas) else None

    raw = args.class_code or args.name or ""
    keys = candidate_keys(raw)
    exact_field = "BJDM" if args.class_code else "KCMC"
    exact = [
        (i, d) for i, d in enumerate(datas) if normalize(d.get(exact_field)) in keys
    ]
    if len(exact) == 1:
        return exact[0][1]
    candidates = exact or [
        (i, d)
        for i, d in enumerate(datas)
        if any(
            k in normalize(d.get("KCMC")) or k in normalize(d.get("BJDM")) for k in keys
        )
    ]
    if len(candidates) == 1:
        return candidates[0][1]
    if len(candidates) > 1:
        print("匹配到多门课程，请用 -c 班级代码 或 -i 索引 精确指定：")
        for i, d in candidates:
            print(describe_course(d, i))
    return None


def main():
    csrf = refresh_csrf()
    if not csrf:
        print(
            "获取 csrfToken 失败：请检查 GS_SESSIONID 是否已过期（重新登录后复制新的 Cookie）。"
        )
        sys.exit(1)
    class_data = {
        "bjdm": "",
        "lx": "0",
        "csrfToken": csrf,
    }

    datas, err = query_courses()
    if err:
        print(err)
        sys.exit(1)

    if not datas:
        print(f"关键词 “{args.word}” 没有搜索到任何课程，请检查 -w。")
        sys.exit(1)

    if args.list:
        print(f"关键词 “{args.word}” 共取到 {len(datas)} 条结果：")
        for idx, course in enumerate(datas):
            print(describe_course(course, idx))
        sys.exit(0)

    target_course = match_target(datas)
    if not target_course:
        if args.index is not None:
            print(f"索引 {args.index} 超出范围（当前共 {len(datas)} 条结果）。")
        print(f"关键词 “{args.word}” 的全部搜索结果：")
        for idx, course in enumerate(datas):
            print(describe_course(course, idx))
        sys.exit(1)

    bjdm = target_course.get("BJDM")
    print(f"目标课程：{describe_course(target_course)}")
    print(f"将使用 bjdm = {bjdm} 抢课")

    i = 0
    while True:
        datas, err = query_courses()
        if err:
            print(f"\n[{beijing_now_str()}] {err}")
            i += 1
            sleep(poll_interval())
            continue

        current = next((d for d in (datas or []) if d.get("BJDM") == bjdm), None)
        if current is None:
            print(
                f"\r[{beijing_now_str()}] 第 {i} 次：搜索结果中暂未找到 {bjdm}，继续等待",
                end="",
            )
            i += 1
            sleep(poll_interval())
            continue

        try:
            has_quota = int(current["DQRS"]) < int(current["KXRS"])
        except (KeyError, TypeError, ValueError):
            has_quota = False

        if has_quota:
            print(
                f"\n[{beijing_now_str()}] {describe_course(current)} -> 有名额，尝试抢课"
            )
            class_data["bjdm"] = bjdm
            while True:
                try:
                    response = requests.post(
                        url,
                        headers=headers,
                        cookies=cookies,
                        data=class_data,
                        timeout=15,
                    ).json()
                except Exception as exc:
                    print(f"抢课请求异常：{type(exc).__name__}: {exc}")
                    sleep(2)
                    continue
                msg = str(response.get("msg") or "")
                print(f"抢课响应：{response}")
                if "容量已满" in msg:
                    print("容量已满，继续等待")
                    break
                elif "频繁" in msg:
                    print("操作频繁（脚本退出，避免触发风控）")
                    sys.exit(0)
                elif response.get("code") == 1 or "成功" in msg:
                    print("抢课成功")
                    sys.exit(0)
                elif "刷新" in msg:
                    res = refresh_csrf()
                    if res:
                        class_data["csrfToken"] = res
                        print("需要刷新 csrfToken，已刷新")
                    else:
                        print("刷新 csrfToken 失败，请检查 Cookie 是否过期")
                        sys.exit(1)
                elif "冲突" in msg:
                    print(f"时间冲突：{msg}")
                    sys.exit(0)
                else:
                    sleep(poll_interval())

        print(
            f"\r[{beijing_now_str()}] 第 {i} 次：暂无名额，继续等待", end=""
        )
        i += 1
        sleep(poll_interval())


if __name__ == "__main__":
    main()
