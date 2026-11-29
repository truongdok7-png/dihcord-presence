"""
DiscordPresence (bản có giao diện) - thay thế PreMiD bằng 1 file exe duy nhất.

Nguồn dữ liệu:
  1. Windows Media Session (SMTC): tên bài/video, nghệ sĩ/kênh, vị trí, thời lượng.
  2. Tiêu đề cửa sổ trình duyệt đang mở (fallback khi không có media).

Giao diện: Tkinter (có sẵn trong Python), ảnh nền tuỳ chỉnh, thu nhỏ xuống khay hệ thống.
"""
import asyncio
import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from urllib.parse import quote, urlparse

import psutil
import pystray
import win32api
import win32event
import win32gui
import win32process
import winerror
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk
from pypresence import ActivityType, Presence
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
)

try:  # Discord từ chối Client ID -> InvalidID (dùng để tự quay về rảnh mặc định)
    from pypresence.exceptions import InvalidID
except Exception:  # noqa: BLE001

    class InvalidID(Exception):
        pass


try:  # Job Object: bot Node.js tự chết theo app, kể cả khi app bị tắt đột ngột
    import win32job
except Exception:  # noqa: BLE001
    win32job = None

try:  # tuỳ chọn: đọc địa chỉ trang từ thanh địa chỉ trình duyệt (pip install uiautomation)
    import uiautomation as auto

    UIA_ERR = ""
except Exception as _e:  # noqa: BLE001
    auto = None
    UIA_ERR = repr(_e)

APP_NAME = "DiscordPresence"
FROZEN = getattr(sys, "frozen", False)
BASE_DIR = Path(sys.executable).parent if FROZEN else Path(__file__).parent
CONFIG_PATH = BASE_DIR / "config.json"
BG_FILE = "background.jpg"  # ảnh nền đã chọn được sao chép vào thư mục app
BOT_DIR = BASE_DIR / "bot"  # thư mục bot Nino (Node.js), đặt cạnh app; có config.json RIÊNG của bot
BOT_PORT = 3000  # cổng API nội bộ (127.0.0.1) để tab Bot Nino gửi lệnh cho bot
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

APP_VERSION = "2.3.0"
ICON_FILE = "app.ico"  # biểu tượng app: đặt cạnh main.py / exe (build.bat thêm --icon app.ico --add-data "app.ico;.")

# Nhật ký update hiển thị trong tab "Nhật ký update" (mới nhất ở trên cùng).
# Mỗi lần update: thêm 1 mục lên ĐẦU danh sách và đổi APP_VERSION ở trên.
# kind: add = Thêm, fix = Sửa, change = Đổi, remove = Bỏ
CHANGELOG = [
    ("2.3.0", "15/11/2026", "Dashboard web cho bot Nino", [
        ("add", "Tab Bot Nino: nút “Mở dashboard” mở trang điều khiển bot trong trình duyệt (tổng quan, người chơi, kinh tế, log, chào sáng / ngủ ngon theo từng server)."),
        ("add", "Dashboard: gửi tin nhắn qua bot tới bất kỳ kênh của bất kỳ server nào bot đang ở."),
        ("remove", "Mục “Gửi nhanh qua bot” trong tab Bot Nino (chuyển sang dashboard)."),
        ("remove", "Chức năng “Ghim tab lên Discord”."),
    ]),
    ("2.2.0", "30/10/2026", "Rảnh tuỳ chỉnh và tích hợp bot Nino", [
        ("add", "Tab Trạng thái rảnh: tự đặt dòng chữ, ảnh, nút bấm và dùng Client ID của bot / app khác cho trạng thái rảnh."),
        ("add", "Khi chuyển sang rảnh, app tự đổi kết nối sang Client ID tuỳ chỉnh; rời rảnh thì quay lại Client ID chính."),
        ("add", "Cửa sổ thu nhỏ, khay hệ thống và tab Trạng thái rảnh dùng chung một công tắc “Chuyển sang rảnh”."),
        ("add", "Tab Bot Nino: bật / tắt / khởi động lại bot ngay trong app, tự bật bot cùng app, gửi chào sáng / ngủ ngon / thông báo."),
        ("add", "Tab Log bot: nhật ký chạy của bot hiện ngay trong app."),
        ("change", "“Hiện trạng thái rảnh” và “Dòng chữ khi rảnh” chuyển từ Cài đặt sang tab Trạng thái rảnh."),
        ("remove", "Trang dashboard HTML của bot (không còn tự mở trình duyệt)."),
    ]),
    ("2.1.0", "26/10/2026", "Chế độ thu nhỏ, tự tách số tập và thông báo nổi", [
        ("add", "Chế độ thu nhỏ: cửa sổ nhỏ luôn nằm trên cùng, chỉ hiện trạng thái đang hiển thị và nút Bật / Tắt."),
        ("add", "Tự tách số tập / mùa từ tiêu đề (“Tập 12”, “Season 2 Episode 5”, “S2E5”…) và đưa vào dòng 2."),
        ("add", "Thông báo nổi dạng chữ nhỏ trên màn hình khi đổi trạng thái (vd: YouTube → Facebook), có công tắc tắt ở tab Tổng quan."),
        ("add", "Biểu tượng app lấy từ file app.ico."),
    ]),
    ("2.0.0", "25/10/2026", "Giao diện mới và ảnh nền tuỳ chỉnh", [
        ("add", "Đổi ảnh nền app bằng ảnh của bạn (mục Giao diện → Chọn ảnh), chỉnh được độ tối và độ mờ."),
        ("add", "Chế độ màu Tối / Sáng."),
        ("add", "Giờ yên lặng: tự ẩn trạng thái trong khung giờ bạn đặt (vd: 23:00 → 07:00)."),
        ("add", "Xuất / nhập cấu hình để sao lưu hoặc chuyển sang máy khác."),
        ("add", "Tab Nhật ký update ngay trong app, có nhãn “Mới” khi có bản mới."),
        ("add", "Biểu tượng khay hiện trạng thái đang hiển thị khi rê chuột vào."),
        ("add", "Tổng quan hiện thời gian đã chạy và số lần cập nhật trạng thái."),
        ("add", "App nhớ kích thước cửa sổ lần trước."),
        ("change", "Làm lại toàn bộ giao diện: thanh điều hướng bên trái, gom cài đặt thành từng nhóm, bỏ viền rối."),
        ("change", "Tab Nhật ký cũ đổi tên thành Hoạt động (tránh nhầm với Nhật ký update), có nút Sao chép."),
        ("remove", "Trạng thái thủ công và Mẫu trạng thái (ít dùng)."),
        ("remove", "Tạm ẩn, vì trùng tác dụng với nút Bật / Tắt Presence."),
        ("remove", "Nút Mở config.json, vì đã có Mở thư mục app."),
        ("fix", "Nhật ký hoạt động giới hạn 500 dòng, ghi đúng giờ phát sinh sự kiện."),
    ]),
    ("1.5.0", "", "Đồng hồ thông minh và trạng thái rảnh", [
        ("add", "Đồng hồ cộng dồn theo từng web, chỉ reset khi đóng hẳn trình duyệt."),
        ("add", "Trạng thái “Đang rảnh” khi không mở web / media."),
        ("add", "Tự ẩn trạng thái web khi bạn không thao tác sau N phút."),
        ("add", "Không bao giờ lộ tab riêng tư / ẩn danh."),
    ]),
    ("1.4.0", "", "Thông tin chi tiết cho video", [
        ("add", "TikTok: lấy caption, @tác giả và ảnh bìa video qua oEmbed."),
        ("add", "YouTube: dùng ảnh thu nhỏ của video làm ảnh lớn."),
        ("fix", "Không lấy nhầm favicon / tiêu đề của tab khác khi đang nghe nhạc ở tab nền."),
    ]),
    ("1.3.0", "", "Favicon và nút bấm", [
        ("add", "Favicon tự động của trang đang xem (ảnh nhỏ hoặc ảnh lớn)."),
        ("add", "Nút bấm dưới thẻ Discord (chung và riêng từng trang), hỗ trợ {title} {artist} {url}…"),
        ("add", "Đọc địa chỉ trang từ thanh địa chỉ trình duyệt (cần thư viện uiautomation)."),
    ]),
    ("1.2.0", "", "Tiện ích hệ thống", [
        ("add", "Chặn từ khoá: tab chứa từ khoá sẽ không hiện lên Discord."),
        ("add", "Thu xuống khay hệ thống, khởi động cùng Windows."),
        ("add", "Trạng thái thủ công và mẫu trạng thái đã lưu."),
    ]),
    ("1.1.0", "", "Danh sách trang web tuỳ chỉnh", [
        ("add", "Thêm / sửa / xoá / sắp xếp các trang web được nhận diện."),
        ("add", "Tuỳ chỉnh dòng 1, dòng 2, ảnh lớn và đồng hồ cho từng trang."),
    ]),
    ("1.0.0", "", "Bản đầu tiên", [
        ("add", "Thay thế PreMiD bằng 1 file exe duy nhất."),
        ("add", "Đọc nhạc / video đang phát qua Windows Media Session và tiêu đề cửa sổ trình duyệt."),
        ("add", "Giao diện Tkinter, kết nối Discord Rich Presence."),
    ]),
]

TYPE_MAP = {
    "watching": ActivityType.WATCHING,
    "listening": ActivityType.LISTENING,
    "playing": ActivityType.PLAYING,
}
TYPE_LABEL = {"watching": "Đang xem", "listening": "Đang nghe", "playing": "Đang chơi"}
LABEL_TYPE = {v: k for k, v in TYPE_LABEL.items()}

BROWSERS = {
    "chrome.exe": "Google Chrome",
    "msedge.exe": "Microsoft Edge",
    "firefox.exe": "Mozilla Firefox",
    "brave.exe": "Brave",
    "opera.exe": "Opera",
    "vivaldi.exe": "Vivaldi",
}


def empty_buttons():
    return [{"label": "", "url": ""}, {"label": "", "url": ""}]


def norm_buttons(raw):
    """Luôn trả về đúng 2 nút {label, url}."""
    out = empty_buttons()
    if isinstance(raw, list):
        for i, b in enumerate(raw[:2]):
            if isinstance(b, dict):
                out[i] = {"label": str(b.get("label", "") or ""), "url": str(b.get("url", "") or "")}
    return out


def new_site(match, name, kind="watching", enabled=True, state="", details="", large_image="", timer=True,
             domain="", favicon=True, buttons=None, buttons_off=False):
    return {
        "enabled": enabled,
        "match": match,
        "name": name,
        "type": kind,
        "state": state,
        "details": details,
        "large_image": large_image,
        "timer": timer,
        "domain": domain,
        "favicon": favicon,
        "buttons": norm_buttons(buttons),
        "buttons_off": buttons_off,
    }


def default_sites():
    return [
        new_site("youtube", "YouTube", "watching", domain="youtube.com"),
        new_site("netflix", "Netflix", "watching", domain="netflix.com"),
        new_site("twitch", "Twitch", "watching", domain="twitch.tv"),
        new_site("tiktok", "TikTok", "watching", domain="tiktok.com"),
        new_site("bilibili", "Bilibili", "watching", domain="bilibili.com"),
        new_site("animevietsub", "AnimeVietSub", "watching"),
        new_site("spotify", "Spotify", "listening", domain="spotify.com"),
        new_site("soundcloud", "SoundCloud", "listening", domain="soundcloud.com"),
        new_site("zing mp3", "Zing MP3", "listening", domain="zingmp3.vn"),
        new_site("nhaccuatui", "NhacCuaTui", "listening", domain="nhaccuatui.com"),
    ]


DEFAULT_CONFIG = {
    "client_id": "",
    "interval_seconds": 5,
    "large_image": "logo",
    "show_media": True,
    "show_browsing": True,
    "browsing_requires_focus": False,
    "browsing_state": "Đang duyệt web ({browser})",
    "show_large_text": True,
    "blacklist_keywords": [],
    "sites": None,
    "auto_start_presence": True,
    "minimize_to_tray": True,
    "start_with_windows": False,
    "favicon_mode": "small",
    "favicon_url_template": "https://www.google.com/s2/favicons?domain={domain}&sz=128",
    "read_address_bar": True,
    "yt_auto_type": True,  # YouTube: tự chọn "Đang nghe" (nhạc) / "Đang xem" (video thường)
    "buttons_enabled": True,
    "buttons": [{"label": "", "url": ""}, {"label": "", "url": ""}],
    "idle_minutes": 0,
    "show_idle": True,
    "idle_details": "Đang rảnh",
    "quiet_enabled": False,
    "quiet_from": "23:00",
    "quiet_to": "07:00",
    "theme": "dark",
    "bg_image": "",
    "bg_dim": 35,
    "bg_blur": 0,
    "window_size": "",
    "seen_version": "",
    "toast_enabled": True,
    "mini_pos": "",
    "idle_custom_enabled": False,
    "idle_custom_client_id": "",
    "idle_custom_type": "listening",
    "idle_custom_details": "Đang rảnh",
    "idle_custom_state": "",
    "idle_custom_large_image": "",
    "idle_custom_large_text": "",
    "idle_custom_timer": False,
    "idle_custom_start": "",  # mốc bắt đầu thanh thời gian: dd/mm/yyyy hh:mm:ss (hoặc timestamp giây); trống = dùng đồng hồ thường
    "idle_custom_end": "",  # mốc kết thúc (kiểu Đang nghe / Đang xem sẽ hiện thanh timeline)
    "idle_custom_pause": False,  # dừng thời gian khi offline, lần online sau chạy tiếp
    "idle_custom_large_url": "",  # link mở ra khi bấm vào ảnh lớn
    "idle_custom_name": "",  # tên hiển thị thay cho tên app (vd "Spotify" -> "Đang nghe Spotify")
    "idle_custom_buttons": [{"label": "", "url": ""}, {"label": "", "url": ""}],
    "bot_auto_start": False,
    "web_default_type": "playing",  # kiểu hiển thị cho web KHÔNG nằm trong danh sách Trang web
}


def save_config(cfg: dict):
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


LEGACY_KEYS = ("custom_sites", "manual", "presets", "paused")  # chức năng đã bỏ -> tự dọn khỏi config
SIZE_RE = re.compile(r"^\d{3,4}x\d{3,4}$")
POS_RE = re.compile(r"^\+-?\d{1,5}\+-?\d{1,5}$")


def parse_ts(s):
    """'18/11/2026 11:00:00' (hoặc 'dd/mm/yyyy hh:mm', 'dd/mm/yyyy', hoặc timestamp giây) -> epoch giây; trống / sai định dạng -> None."""
    s = str(s or "").strip()
    if s.isdigit() and len(s) >= 9:
        return int(s)
    for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            return int(time.mktime(datetime.strptime(s, fmt).timetuple()))
        except (ValueError, OverflowError):
            pass
    return None


def parse_hhmm(s):
    """'23:30' -> số phút trong ngày; sai định dạng -> None."""
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(s or ""))
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return h * 60 + mi if h < 24 and mi < 60 else None


def in_quiet_hours(cfg):
    """Đang trong khung giờ yên lặng (kể cả khung qua nửa đêm như 23:00 -> 07:00)?"""
    if not cfg.get("quiet_enabled"):
        return False
    a, b = parse_hhmm(cfg.get("quiet_from")), parse_hhmm(cfg.get("quiet_to"))
    if a is None or b is None or a == b:
        return False
    now = datetime.now()
    cur = now.hour * 60 + now.minute
    return (a <= cur < b) if a < b else (cur >= a or cur < b)


def normalize_config(raw: dict):
    """Gộp với mặc định và làm sạch. Trả về (cfg, dirty); dirty = cần ghi lại file."""
    dirty = False
    cfg = {**DEFAULT_CONFIG, **raw}

    # Nâng cấp từ bản cũ: custom_sites -> sites (gộp chung với danh sách mặc định)
    if not isinstance(cfg.get("sites"), list):
        custom = [
            new_site(str(s["match"]), s.get("name") or str(s["match"]), str(s.get("type", "watching")).lower())
            for s in raw.get("custom_sites", [])
            if isinstance(s, dict) and s.get("match")
        ]
        cfg["sites"] = custom + default_sites()
        dirty = True
    for k in LEGACY_KEYS:
        if k in cfg:
            cfg.pop(k)
            dirty = True

    clean = []
    for s in cfg["sites"]:
        if not isinstance(s, dict) or not s.get("match"):
            continue
        base = new_site(str(s["match"]), s.get("name") or str(s["match"]))
        base.update({k: s[k] for k in base if k in s})
        if base["type"] not in TYPE_MAP:
            base["type"] = "watching"
        clean.append(base)
    cfg["sites"] = clean

    cfg["buttons"] = norm_buttons(cfg.get("buttons"))
    if cfg.get("favicon_mode") not in ("off", "small", "large"):
        cfg["favicon_mode"] = "small"
    if cfg.get("theme") not in ("dark", "light"):
        cfg["theme"] = "dark"
    for key, lo, hi in (("bg_dim", 0, 85), ("bg_blur", 0, 20)):
        try:
            cfg[key] = min(max(int(cfg[key]), lo), hi)
        except (TypeError, ValueError):
            cfg[key] = DEFAULT_CONFIG[key]
    for key in ("quiet_from", "quiet_to"):
        if parse_hhmm(cfg.get(key)) is None:
            cfg[key] = DEFAULT_CONFIG[key]
    if not isinstance(cfg.get("window_size"), str) or not SIZE_RE.match(cfg["window_size"]):
        cfg["window_size"] = ""
    if not isinstance(cfg.get("mini_pos"), str) or not POS_RE.match(cfg["mini_pos"]):
        cfg["mini_pos"] = ""
    cfg["toast_enabled"] = bool(cfg.get("toast_enabled", True))
    if not isinstance(cfg.get("blacklist_keywords"), list):
        cfg["blacklist_keywords"] = []
    cfg["idle_custom_enabled"] = bool(cfg.get("idle_custom_enabled", False))
    cfg["idle_custom_client_id"] = str(cfg.get("idle_custom_client_id") or "").strip()
    if cfg.get("idle_custom_type") not in TYPE_MAP:
        cfg["idle_custom_type"] = "listening"
    for key in ("idle_custom_details", "idle_custom_state", "idle_custom_large_image", "idle_custom_large_text"):
        cfg[key] = str(cfg.get(key) or "")
    cfg["idle_custom_timer"] = bool(cfg.get("idle_custom_timer", False))
    for key in ("idle_custom_start", "idle_custom_end", "idle_custom_large_url", "idle_custom_name"):
        cfg[key] = str(cfg.get(key) or "").strip()
    cfg["idle_custom_pause"] = bool(cfg.get("idle_custom_pause", False))
    cfg["idle_custom_buttons"] = norm_buttons(cfg.get("idle_custom_buttons"))
    cfg["bot_auto_start"] = bool(cfg.get("bot_auto_start", False))
    if cfg.get("web_default_type") not in TYPE_MAP:
        cfg["web_default_type"] = "playing"
    return cfg, dirty


def load_config() -> dict:
    raw, dirty = {}, False
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("config không phải object")
        except Exception:
            try:
                CONFIG_PATH.replace(CONFIG_PATH.with_suffix(".json.bak"))
            except Exception:
                pass
            raw, dirty = {}, True
    else:
        dirty = True

    cfg, d2 = normalize_config(raw)
    if dirty or d2:
        save_config(cfg)
    return cfg


# ---------------------------------------------------------------- Windows helpers

async def read_media():
    """Trả về dict thông tin media đang PHÁT, hoặc None."""
    mgr = await SessionManager.request_async()
    session = mgr.get_current_session()
    if session is None:
        return None
    info = session.get_playback_info()
    if info.playback_status != PlaybackStatus.PLAYING:
        return None
    props = await session.try_get_media_properties_async()
    tl = session.get_timeline_properties()
    pos = tl.position.total_seconds()
    dur = (tl.end_time - tl.start_time).total_seconds()

    # Trình duyệt chỉ cập nhật "position" khi play/pause/tua. Vị trí thật bây giờ
    # = position + thời gian đã trôi qua kể từ last_updated_time (nhân tốc độ phát).
    try:
        lut = tl.last_updated_time
        if lut.tzinfo is None:
            lut = lut.replace(tzinfo=timezone.utc)
        elapsed = (datetime.now(timezone.utc) - lut).total_seconds()
        rate = info.playback_rate or 1.0
        if 0 <= elapsed < 6 * 3600:
            pos += elapsed * rate
    except Exception:
        pass
    if dur > 0:
        pos = min(max(pos, 0.0), dur)

    return {
        "app": (session.source_app_user_model_id or "").lower(),
        "title": props.title or "",
        "artist": props.artist or "",
        "pos": pos,
        "dur": dur,
    }


PRIVATE_RE = re.compile(r"inprivate|incognito|private browsing|ẩn danh", re.I)
SUFFIX_RE = re.compile(
    r"\s[-–—]\s(Google Chrome|Microsoft.? Edge|Mozilla Firefox|Brave|Opera|Vivaldi).*$", re.I
)
DOMAIN_RE = re.compile(r"^[\w-]+(\.[\w-]+)+$")
SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.I)


def _browser_window_info(hwnd):
    """(tiêu đề sạch, tên trình duyệt, là_tab_riêng_tư, hwnd) nếu hwnd là cửa sổ trình duyệt, ngược lại None."""
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        exe = psutil.Process(pid).name().lower()
    except Exception:
        return None
    if exe not in BROWSERS:
        return None
    title = win32gui.GetWindowText(hwnd)
    if not title:
        return None
        
    # 1. Xoá đuôi tên trình duyệt gốc (vd: - Google Chrome)
    title = SUFFIX_RE.sub("", title).strip()
    
    # 2. Xoá chữ "và X trang nữa" cùng với mọi thứ phía sau nó (bao gồm cả Profile dính kèm)
    title = re.sub(r"\s+(và|and)\s+\d+\s+(trang nữa|more pages|more tabs).*$", "", title, flags=re.I).strip()
    
    # 3. Xoá tên Profile ở cuối cửa sổ trong trường hợp không có chữ nhóm tab
    title = re.sub(r"\s+[-–—]\s+(Profile\s*\d+|Cá nhân|Personal|Công việc|Work)$", "", title, flags=re.I).strip()
    
    return title, BROWSERS[exe], bool(PRIVATE_RE.search(title)), hwnd


def foreground_browser_title():
    """(tiêu đề, tên trình duyệt, hwnd) của cửa sổ đang focus, nếu là trình duyệt."""
    hwnd = win32gui.GetForegroundWindow()
    if not hwnd:
        return None
    info = _browser_window_info(hwnd)
    if not info or info[2]:
        return None  # không bao giờ lộ tab riêng tư
    return info[0], info[1], info[3]


def top_browser_title():
    """Cửa sổ trình duyệt nằm TRÊN CÙNG (không cần đang focus). Trả về (tiêu đề, trình duyệt, hwnd)."""
    found = []

    def cb(hwnd, _):
        if found:
            return True
        if not win32gui.IsWindowVisible(hwnd) or win32gui.IsIconic(hwnd):
            return True
        info = _browser_window_info(hwnd)
        if info:
            found.append(info)
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        pass
    if not found or found[0][2]:
        return None
    return found[0][0], found[0][1], found[0][3]


def idle_seconds():
    """Số giây kể từ lần cuối bạn động vào chuột/bàn phím."""
    try:
        return ((win32api.GetTickCount() - win32api.GetLastInputInfo()) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


# ---------------------------------------------------------------- URL / tên miền / favicon

KNOWN_DOMAINS = {
    "youtube": "youtube.com",
    "netflix": "netflix.com",
    "twitch": "twitch.tv",
    "tiktok": "tiktok.com",
    "bilibili": "bilibili.com",
    "spotify": "spotify.com",
    "soundcloud": "soundcloud.com",
    "zing mp3": "zingmp3.vn",
    "nhaccuatui": "nhaccuatui.com",
}
DEFAULT_FAVICON_TPL = "https://www.google.com/s2/favicons?domain={domain}&sz=128"


def normalize_url(val):
    """Chuẩn hoá chuỗi trong thanh địa chỉ thành URL http(s); trả về None nếu không phải URL."""
    val = (val or "").strip()
    if not val or re.search(r"\s", val):
        return None
    if not SCHEME_RE.match(val):
        val = "https://" + val  # Chrome/Edge ẩn "https://" trong thanh địa chỉ
    try:
        p = urlparse(val)
        host = p.hostname
    except ValueError:
        return None
    if p.scheme not in ("http", "https") or not host or not DOMAIN_RE.match(host):
        return None
    return val


def host_of(url):
    try:
        h = (urlparse(url or "").hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


def clean_domain(d):
    d = SCHEME_RE.sub("", (d or "").strip().lower()).split("/")[0].split(":")[0]
    return d[4:] if d.startswith("www.") else d


def guess_domain(site):
    """Tên miền suy ra từ cấu hình của site (ô 'Tên miền' > từ khoá dạng tên miền > danh sách có sẵn)."""
    if not site:
        return ""
    d = clean_domain(site.get("domain", ""))
    if d:
        return d
    m = clean_domain(site.get("match", ""))
    if DOMAIN_RE.match(m):
        return m
    return KNOWN_DOMAINS.get(site.get("match", "").strip().lower(), "")


def resolve_domain(site, url):
    """Ưu tiên: tên miền khai báo cho site > tên miền của URL đọc được > đoán từ cấu hình."""
    if site and clean_domain(site.get("domain", "")):
        return clean_domain(site["domain"])
    if url:
        return host_of(url)
    return guess_domain(site)


_url_cache = {}
_media_ctx = {}  # (app, tiêu đề media) -> (site, url) của tab đã phát media


# --- Đồng hồ cộng dồn theo từng web (chỉ reset khi đóng hẳn trình duyệt) ---
_site_acc = {}                # khoá web -> số giây đã xem cộng dồn từ các lần trước
_site_cur = [None, 0.0, 0.0]  # [khoá đang xem, mốc bắt đầu lần xem này, lần cuối còn thấy]
_site_seen = [False]          # tick hiện tại có dùng đồng hồ hay không


def _site_close(end=None):
    """Chốt lần xem hiện tại vào tổng thời gian của web đó."""
    key, since, _ = _site_cur
    if key is not None:
        _site_acc[key] = _site_acc.get(key, 0.0) + max(0.0, (end or time.time()) - since)
    _site_cur[0] = None


def site_start(key):
    """Mốc 'start' để Discord hiện đúng tổng thời gian đã xem web này (cộng dồn qua các lần quay lại)."""
    now = time.time()
    if _site_cur[0] == key and now - _site_cur[2] > 60:
        _site_close(_site_cur[2])  # app bị tạm dừng / máy ngủ lâu -> không tính khoảng trống
    if _site_cur[0] != key:
        _site_close()
        _site_cur[:] = [key, now, now]
    _site_cur[2] = now
    _site_seen[0] = True
    return int(_site_cur[1] - _site_acc.get(key, 0.0))


def any_browser_window():
    """Còn cửa sổ trình duyệt nào đang mở không (kể cả đang thu nhỏ)."""
    found = []

    def cb(hwnd, _):
        if not found and win32gui.IsWindowVisible(hwnd) and _browser_window_info(hwnd):
            found.append(hwnd)
        return True

    try:
        win32gui.EnumWindows(cb, None)
    except Exception:
        return True  # lỗi thì coi như còn mở, tránh reset nhầm
    return bool(found)


def _site_tick_begin():
    _site_seen[0] = False
    if (_site_acc or _site_cur[0] is not None) and not any_browser_window():
        _site_acc.clear()  # đóng hẳn trình duyệt -> reset toàn bộ đồng hồ
        _site_cur[0] = None


def _site_tick_end():
    if not _site_seen[0]:
        _site_close()  # tick này không ở trang nào có đồng hồ -> ngừng cộng dồn


def _uia_read(hwnd, out):
    """Chạy trong luồng riêng để UI Automation không đụng COM của luồng engine (winrt)."""
    try:
        with auto.UIAutomationInitializerInThread():
            win = auto.ControlFromHandle(hwnd)
            if win is None:
                return
            edit = win.EditControl(searchDepth=16)  # ô Edit đầu tiên của cửa sổ = thanh địa chỉ
            if edit.Exists(1.5, 0.25):
                vp = edit.GetValuePattern()
                if vp is not None:
                    out.append(vp.Value)
    except Exception:
        pass


def read_address_bar(hwnd, title):
    """Đọc URL từ thanh địa chỉ của cửa sổ trình duyệt (cần thư viện uiautomation). Có cache 20 giây."""
    if auto is None:
        return None
    now = time.time()
    hit = _url_cache.get((hwnd, title))
    if hit and now - hit[1] < 20:
        return hit[0]
    out = []
    t = threading.Thread(target=_uia_read, args=(hwnd, out), daemon=True)
    t.start()
    t.join(4)
    url = normalize_url(out[0]) if out else None
    if len(_url_cache) > 40:
        _url_cache.clear()
    _url_cache[(hwnd, title)] = (url, now)
    return url


class IconCache:
    """Tải favicon về (để kiểm tra link còn sống + hiện xem trước trong app). Có cache."""

    def __init__(self):
        self.imgs = {}  # url -> PIL.Image hoặc None (tải lỗi)
        self.times = {}
        self.pending = set()
        self.lock = threading.Lock()

    @staticmethod
    def _download(url):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 DiscordPresence"})
            with urllib.request.urlopen(req, timeout=6) as r:
                data = r.read(2_000_000)
            img = Image.open(io.BytesIO(data))
            img.load()
            return img.convert("RGBA")
        except Exception:
            return None

    def fetch(self, url):
        """Tải (chặn) và trả về ảnh hoặc None. Ảnh lỗi được thử lại sau 5 phút."""
        with self.lock:
            if url in self.imgs and (self.imgs[url] is not None or time.time() - self.times.get(url, 0) < 300):
                return self.imgs[url]
        img = self._download(url)
        with self.lock:
            self.imgs[url] = img
            self.times[url] = time.time()
        return img

    def request(self, url):
        """Tải ngầm, không chặn (dùng cho giao diện)."""
        with self.lock:
            if url in self.imgs or url in self.pending:
                return
            self.pending.add(url)

        def work():
            try:
                self.fetch(url)
            finally:
                with self.lock:
                    self.pending.discard(url)

        threading.Thread(target=work, daemon=True).start()


ICONS = IconCache()


# ---------------------------------------------------------------- Logic tạo activity

def find_site(cfg, *texts):
    """Trả về mục site khớp đầu tiên (kể cả site đang tắt), hoặc None."""
    blob = " ".join(texts).lower()
    for s in cfg["sites"]:
        if s["match"].lower() in blob:
            return s
    return None


def blocked(cfg, *texts):
    blob = " ".join(texts).lower()
    return any(k.lower() in blob for k in cfg["blacklist_keywords"] if k.strip())


def fill(template, **vals):
    for k, v in vals.items():
        template = template.replace("{" + k + "}", str(v))
    return template


def fill_url(template, vals):
    """Điền placeholder vào link. {x_q} = bản đã mã hoá URL (dùng trong link tìm kiếm)."""
    for k, v in vals.items():
        template = template.replace("{" + k + "_q}", quote(str(v), safe=""))
        template = template.replace("{" + k + "}", str(v))
    return template


def clip(text):
    text = (text or "").strip()[:128]
    if len(text) == 1:
        text += "\u200b"  # Discord yêu cầu tối thiểu 2 ký tự
    return text


PLACEHOLDER_RE = re.compile(r"\{\w+\}")


def common_vals(title, artist, site, browser, url, domain):
    return {
        "title": title or "",
        "artist": artist or "",
        "site": site or "",
        "browser": browser or "",
        "url": url or "",
        "domain": domain or "",
    }


def make_buttons(cfg, own, vals):
    """Tạo tối đa 2 nút hợp lệ. Nút riêng (site / thủ công) ưu tiên hơn nút chung."""
    if not cfg.get("buttons_enabled", True):
        return None

    def filled(lst):
        return [b for b in (lst or []) if (b.get("label") or "").strip() and (b.get("url") or "").strip()]

    src = filled(own) or filled(cfg.get("buttons"))
    uvals = {k: v for k, v in vals.items() if v}  # giá trị trống -> placeholder không điền được -> bỏ nút
    out = []
    for b in src[:2]:
        label = fill(b["label"], **vals).strip()[:32]
        url = fill_url(b["url"].strip(), uvals).strip()
        if (
            not label
            or len(url) > 512
            or PLACEHOLDER_RE.search(url)
            or not url.lower().startswith(("http://", "https://"))
        ):
            continue
        out.append({"label": label, "url": url})
    return out or None


def favicon_url(template, domain, size=128):
    return (template or DEFAULT_FAVICON_TPL).replace("{domain}", domain).replace("{size}", str(size))


def favicon_fields(cfg, domain):
    mode = cfg.get("favicon_mode", "small")
    if mode == "off" or not domain:
        return {}
    url = favicon_url(cfg.get("favicon_url_template"), domain)
    if not url.lower().startswith(("http://", "https://")) or len(url) > 256:
        return {}
    if ICONS.fetch(url) is None:  # link chết -> không gửi, tránh Discord hiện ảnh lỗi
        return {}
    if mode == "large":
        return {"large_image": url}
    return {"small_image": url, "small_text": domain}


def visuals(cfg, domain, vals, own_buttons=None, favicon=True, no_buttons=False):
    """Phần ảnh favicon + nút bấm gắn thêm vào activity."""
    out = {}
    if favicon:
        out.update(favicon_fields(cfg, domain))
    if not no_buttons:
        b = make_buttons(cfg, own_buttons, vals)
        if b:
            out["buttons"] = b
    return out


def _norm(s):
    return re.sub(r"\W+", " ", (s or "").lower()).strip()


def same_media(tab_title, media_title):
    """Tab trình duyệt trên cùng có phải là tab đang phát media không (so tiêu đề)."""
    a, b = _norm(tab_title), _norm(media_title)
    return bool(a and b and (a in b or b in a))


FORCE_IDLE = [False]  # bật bằng nút "Chuyển sang rảnh" (cửa sổ thu nhỏ / khay / tab Trạng thái rảnh), không lưu vào config
IDLE_SINCE = [0.0]  # thời điểm bắt đầu rảnh, dùng cho đồng hồ của rảnh tuỳ chỉnh

# Dừng thời gian khi offline: mỗi vòng lặp đang kết nối Discord ghi lại "lần online gần nhất"; khoảng trống giữa 2 lần
# (tắt app / tắt Discord) được cộng vào TL["shift"] để mốc start / end của rảnh tuỳ chỉnh dời theo -> thanh thời gian đứng yên lúc offline.
TL_PATH = BASE_DIR / "idle_timeline.json"
TL = {"seen": 0.0, "shift": 0.0, "sig": "", "saved": 0.0}


def tl_load():
    try:
        d = json.loads(TL_PATH.read_text(encoding="utf-8"))
        TL.update(seen=float(d.get("seen", 0)), shift=float(d.get("shift", 0)), sig=str(d.get("sig", "")))
    except Exception:
        pass


def tl_save(force=False):
    now = time.time()
    if not force and now - TL["saved"] < 10:
        return
    TL["saved"] = now
    try:
        TL_PATH.write_text(json.dumps({k: TL[k] for k in ("seen", "shift", "sig")}), encoding="utf-8")
    except OSError:
        pass


def tl_sig(cfg):
    """Chữ ký mốc thời gian đang dùng chế độ dừng thời gian; trống nếu không dùng."""
    if cfg.get("idle_custom_pause") and (cfg.get("idle_custom_start") or cfg.get("idle_custom_end")):
        return f"{cfg.get('idle_custom_start')}|{cfg.get('idle_custom_end')}"
    return ""


def tl_beat(cfg):
    now = time.time()
    sig = tl_sig(cfg)
    if not sig:
        TL["seen"] = 0.0  # tắt chế độ: lần bật lại sẽ tính từ đầu, không cộng khoảng thời gian cũ
        return
    if sig != TL["sig"]:  # đổi mốc thời gian -> bắt đầu lại
        TL.update(sig=sig, shift=0.0, seen=now)
        tl_save(True)
        return
    gap = max(30.0, 3 * float(cfg.get("interval_seconds", 5) or 5))
    if TL["seen"] and now - TL["seen"] > gap:
        TL["shift"] += now - TL["seen"]
    TL["seen"] = now
    tl_save()


def tl_apply(act):
    """Dừng thời gian khi offline: dời start / end theo thời gian đã offline (dùng cho cả thẻ trong app lẫn Discord)."""
    if act and act.get("_tl_sig") and act["_tl_sig"] == TL["sig"] and act.get("start"):
        act = {**act, "start": act["start"] + int(TL["shift"])}
        if act.get("end"):
            act["end"] += int(TL["shift"])
    return act


def custom_idle(cfg):
    """Cấu hình rảnh tuỳ chỉnh nếu đang bật và có Client ID hợp lệ; ngược lại None (dùng rảnh mặc định)."""
    if not cfg.get("idle_custom_enabled"):
        return None
    cid = str(cfg.get("idle_custom_client_id") or "").strip()
    if not cid.isdigit():
        return None
    kind = cfg.get("idle_custom_type")
    return {
        "client_id": cid,
        "type": kind if kind in TYPE_MAP else "listening",
        "details": cfg.get("idle_custom_details") or "",
        "state": cfg.get("idle_custom_state") or "",
        "large_image": (cfg.get("idle_custom_large_image") or "").strip(),
        "large_text": cfg.get("idle_custom_large_text") or "",
        "timer": bool(cfg.get("idle_custom_timer")),
        "start": cfg.get("idle_custom_start") or "",
        "end": cfg.get("idle_custom_end") or "",
        "large_url": (cfg.get("idle_custom_large_url") or "").strip(),
        "name": (cfg.get("idle_custom_name") or "").strip(),
        "buttons": cfg.get("idle_custom_buttons"),
    }


def build_activity(cfg):
    """Trả về dict activity hoặc None."""
    if FORCE_IDLE[0]:  # bỏ qua media / web, chỉ hiện trạng thái rảnh
        cfg = {**cfg, "show_media": False, "show_browsing": False, "show_idle": True}
    _site_tick_begin()
    if in_quiet_hours(cfg):
        _site_tick_end()
        return None
    act = _build_activity(cfg)
    _site_tick_end()
    if act is not None and not cfg.get("show_large_text", True) and not act.get("_cid"):
        act.pop("large_text", None)  # ẩn dòng chữ dưới cùng
    if act is not None and act.get("_idle"):
        IDLE_SINCE[0] = IDLE_SINCE[0] or time.time()
        if act.pop("_idle_timer", False):
            act["start"] = int(IDLE_SINCE[0])
    else:
        IDLE_SINCE[0] = 0.0
    return act


def _site_kwargs(site):
    if not site:
        return {}
    return {
        "own_buttons": site.get("buttons"),
        "favicon": site.get("favicon", True),
        "no_buttons": site.get("buttons_off", False),
    }


def get_yt_thumb(url):
    """Trích xuất ID video YouTube từ URL và trả về link ảnh thumbnail (None nếu không phải link video)."""
    if not url:
        return None
    m = re.search(r"(?:[?&]v=|youtu\.be/|shorts/|/live/)([a-zA-Z0-9_-]{11})", url)
    if m:
        return f"https://img.youtube.com/vi/{m.group(1)}/mqdefault.jpg"
    return None


_tt_cache = {}  # url -> (info hoặc None, thời điểm)
TT_VIDEO_RE = re.compile(r"/(?:video|photo)/\d+")


def tiktok_info(domain, url):
    """Lấy caption / tác giả / thumbnail của video TikTok qua oEmbed (cần URL dạng .../@user/video/ID)."""
    if not url or not domain.endswith("tiktok.com") or not TT_VIDEO_RE.search(url):
        return None
    clean = url.split("?")[0].split("#")[0]
    now = time.time()
    hit = _tt_cache.get(clean)
    if hit and (hit[0] is not None or now - hit[1] < 300):
        return hit[0]
    info = None
    try:
        api = "https://www.tiktok.com/oembed?url=" + quote(clean, safe="")
        req = urllib.request.Request(api, headers={"User-Agent": "Mozilla/5.0 DiscordPresence"})
        with urllib.request.urlopen(req, timeout=6) as r:
            data = json.loads(r.read(500_000).decode("utf-8", "replace"))
        thumb = data.get("thumbnail_url") or ""
        info = {
            "caption": " ".join((data.get("title") or "").split()),
            "author": data.get("author_unique_id") or data.get("author_name") or "",
            "thumb": thumb if thumb.lower().startswith("http") and len(thumb) <= 256 else None,
        }
    except Exception:
        info = None
    if len(_tt_cache) > 100:
        _tt_cache.clear()
    _tt_cache[clean] = (info, now)
    return info


def apply_tiktok(act, site, info):
    """Ghi caption TikTok lên dòng 1, @tác giả lên dòng 2 (trừ khi trang đã tự chỉnh dòng đó)."""
    if not info:
        return
    if info["caption"] and not (site and site["details"]):
        act["details"] = clip(info["caption"])
    if info["author"] and not (site and site["state"]):
        act["state"] = clip("@" + info["author"].lstrip("@"))


_EP_SXE_RE = re.compile(r"\bS(?:eason)?\s*(\d{1,2})\s*[,.\-–:|]?\s*E(?:p(?:isode)?)?\s*\.?\s*(\d{1,4})\b", re.I)
_EP_RE = re.compile(r"\b(?:Tập|Tap|Episode|Ep)\.?\s*#?(\d{1,4})\b", re.I)
_SEASON_RE = re.compile(r"\b(?:Mùa|Season|Phần)\s*(\d{1,2})\b", re.I)


def parse_episode(title):
    """Tách số tập / mùa từ tiêu đề: 'Tập 12' -> 'Tập 12'; 'Season 2 Episode 5' hoặc 'S2E5' -> 'Mùa 2 · Tập 5'.
    Không thấy số tập -> chuỗi rỗng."""
    t = title or ""
    m = _EP_SXE_RE.search(t)
    if m:
        return f"Mùa {int(m.group(1))} · Tập {int(m.group(2))}"
    m = _EP_RE.search(t)
    if not m:
        return ""
    s = _SEASON_RE.search(t)
    return (f"Mùa {int(s.group(1))} · " if s else "") + f"Tập {int(m.group(1))}"


def apply_episode(act, site, title):
    """Đưa số tập / mùa vào dòng 2 (trừ khi trang đã tự chỉnh dòng 2, hoặc là trang nghe nhạc)."""
    if site and (site["state"] or site["type"] == "listening"):
        return
    ep = parse_episode(title)
    if ep:
        act["state"] = clip(ep)


def apply_visuals(act, cfg, domain, vals, url, thumb=None, **kw):
    """Gắn favicon + nút bấm vào activity.

    - Không xem video YouTube: favicon hiện như bình thường (nhỏ hoặc lớn theo cài đặt).
    - Đang xem video YouTube: thumbnail video làm ảnh lớn; favicon (nếu có) chuyển thành biểu tượng nhỏ.
    """
    vis = visuals(cfg, domain, vals, **kw)
    thumb = thumb or (get_yt_thumb(url) if domain.endswith("youtube.com") else None)
    if thumb and ICONS.fetch(thumb) is not None:  # link thumbnail còn sống mới dùng
        fav_large = vis.pop("large_image", None)
        if fav_large and "small_image" not in vis:
            vis["small_image"] = fav_large
            vis["small_text"] = domain
        act.update(vis)
        act["large_image"] = thumb
    else:
        act.update(vis)


_yt_cat_cache = {}  # video id -> (True/False/None, thời điểm)
YT_ID_RE = re.compile(r"(?:[?&]v=|youtu\.be/|shorts/|/live/)([a-zA-Z0-9_-]{11})")
MUSIC_TITLE_RE = re.compile(
    r"official\s*(music\s*)?(video|mv|audio|lyric)|music\s*video|lyrics?\s*video|\blyrics?\b|visualizer|karaoke"
    r"|[\(\[【]\s*(mv|m/v|audio|lyrics?|official[^\)\]】]*)\s*[\)\]】]|\bmv\b|nhạc",
    re.I,
)


def yt_is_music(url, title="", artist=""):
    """Video YouTube thường có phải video ca nhạc không?
    1) Kênh '... - Topic' / VEVO -> nhạc.
    2) Đọc danh mục (category) của video từ trang watch (cache theo video id) -> 'Music' là nhạc.
    3) Không đọc được thì đoán theo tiêu đề (MV, Official Audio, Lyrics, Karaoke...)."""
    if (artist or "").strip().lower().endswith(("- topic", "vevo")):
        return True
    m = YT_ID_RE.search(url or "")
    if m:
        vid, now = m.group(1), time.time()
        hit = _yt_cat_cache.get(vid)
        if not (hit and (hit[0] is not None or now - hit[1] < 300)):
            res = None
            try:
                req = urllib.request.Request(
                    "https://www.youtube.com/watch?v=" + vid,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) DiscordPresence",
                             "Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1"},
                )
                with urllib.request.urlopen(req, timeout=6) as r:
                    html = r.read(2_000_000).decode("utf-8", "replace")
                mc = re.search(r'"category":"([^"]+)"', html)
                if mc:
                    res = mc.group(1) == "Music"
            except Exception:
                res = None
            if len(_yt_cat_cache) > 200:
                _yt_cat_cache.clear()
            hit = _yt_cat_cache[vid] = (res, now)
        if hit[0] is not None:
            return hit[0]
    return bool(MUSIC_TITLE_RE.search(title or ""))


def yt_classify(cfg, site, url, win_title, title, artist):
    """Trả về (is_youtube, is_youtube_music, is_music_content)."""
    host = host_of(url) if url else ""
    is_ytm = host == "music.youtube.com" or (not host and "youtube music" in (win_title or "").lower())
    is_yt = is_ytm or host.endswith("youtube.com") or host == "youtu.be" or bool(site and site["match"].lower() == "youtube")
    if not is_yt or not cfg.get("yt_auto_type", True):
        return is_yt, is_ytm, False
    return True, is_ytm, is_ytm or yt_is_music(url, title, artist)


def _build_activity(cfg):
    now = time.time()
    large = cfg["large_image"]
    use_url = cfg.get("read_address_bar", True)

    # 1) Media đang phát
    if cfg["show_media"]:
        media = asyncio.run(read_media())
        if media and media["title"]:
            from_browser = any(b[:-4] in media["app"] for b in BROWSERS)
            bt = top_browser_title() if from_browser else None
            site = find_site(cfg, media["app"], media["title"], media["artist"])

            # Tab trên cùng có đúng là tab đang phát media không? (nếu không thì KHÔNG được lấy
            # site/favicon/URL từ tab đó, nếu không sẽ ra tiêu đề YouTube + favicon của trang khác)
            url = None
            other_tab = False
            if from_browser:
                key = (media["app"], _norm(media["title"]))
                tab_is_media = bool(bt) and (
                    same_media(bt[0], media["title"]) or (site is not None and find_site(cfg, bt[0]) is site)
                )
                other_tab = bool(bt) and not tab_is_media  # đang ở tab khác -> bỏ qua media, hiện trạng thái duyệt web
                if tab_is_media:
                    if site is None:
                        site = find_site(cfg, bt[0])
                    if use_url:
                        url = read_address_bar(bt[2], bt[0])
                        if url and site is None:
                            site = find_site(cfg, host_of(url))  # nhận diện theo tên miền
                    if len(_media_ctx) > 20:
                        _media_ctx.clear()
                    _media_ctx[key] = (site, url)
                elif key in _media_ctx:
                    # đang ở tab khác: dùng lại thông tin đã biết của tab phát media (vd. YouTube)
                    c_site, c_url = _media_ctx[key]
                    site = site or c_site
                    url = c_url
            if not other_tab and site and not site["enabled"]:
                return None  # site này đã bị tắt -> không hiển thị gì
            if not other_tab:

                # "artist" của video trên web đôi khi chỉ là tên miền CDN (stream.xxx.com) -> bỏ
                artist = "" if DOMAIN_RE.match(media["artist"].strip()) else media["artist"]
                if not blocked(cfg, media["title"], media["artist"], url or ""):
                    domain = resolve_domain(site, url)
                    site_name = site["name"] if site else "Media"
                    kind = TYPE_MAP[site["type"]] if site else ActivityType.LISTENING
                    # YouTube: YouTube Music / video ca nhạc -> "Đang nghe"; video thường -> "Đang xem"
                    is_yt, is_ytm, is_music = yt_classify(cfg, site, url, bt[0] if bt else "", media["title"], media["artist"])
                    if is_yt and cfg.get("yt_auto_type", True):
                        kind = ActivityType.LISTENING if is_music else ActivityType.WATCHING
                        if is_ytm:
                            site_name, domain = "YouTube Music", "music.youtube.com"
                    vals = common_vals(media["title"], artist, site_name, "", url, domain)
                    details = fill(site["details"], **vals) if site and site["details"] else media["title"]
                    if site and site["state"]:
                        state = "" if site["state"].strip() == "-" else fill(site["state"], **vals)
                    else:
                        state = artist or (site["name"] if site else "Đang phát")
                
                    act = {
                        "details": clip(details),
                        "state": clip(state),
                        "large_image": (site["large_image"] if site and site["large_image"] else large),
                        "large_text": site_name,
                        "activity_type": kind,
                    }

                    if not site or site["timer"]:
                        act["start"] = int(now - media["pos"])
                        if media["dur"] > 0:
                            act["end"] = int(now - media["pos"] + media["dur"])
                    act["_src"] = site["name"] if site else (domain or "Media")  # nhãn nguồn, dùng cho thông báo nổi
                    if kind != ActivityType.LISTENING:
                        apply_episode(act, site, media["title"])
                    tt = tiktok_info(domain, url)
                    apply_tiktok(act, site, tt)
                    apply_visuals(act, cfg, domain, vals, url, thumb=(tt or {}).get("thumb"), **_site_kwargs(site))
                    return act

    # 2) Đang duyệt web
    if cfg["show_browsing"]:
        idle_limit = float(cfg.get("idle_minutes", 0) or 0) * 60
        if idle_limit and idle_seconds() > idle_limit:
            return None  # vắng mặt quá lâu -> tạm ẩn
        fg = foreground_browser_title() if cfg["browsing_requires_focus"] else top_browser_title()
        if fg and fg[0]:
            title, browser, hwnd = fg
            url = read_address_bar(hwnd, title) if use_url else None
            if not blocked(cfg, title, url or ""):
                site = find_site(cfg, title, host_of(url)) if url else find_site(cfg, title)
                if site and not site["enabled"]:
                    return None
                domain = resolve_domain(site, url)
                site_name = site["name"] if site else browser
                vals = common_vals(title, "", site_name, browser, url, domain)
                kind = TYPE_MAP[site["type"]] if site else TYPE_MAP.get(cfg.get("web_default_type"), ActivityType.PLAYING)
                if cfg.get("yt_auto_type", True) and host_of(url or "") == "music.youtube.com":
                    kind = ActivityType.LISTENING
                    site_name, domain = "YouTube Music", "music.youtube.com"
                details = fill(site["details"], **vals) if site and site["details"] else title
                if site and site["state"]:
                    state = "" if site["state"].strip() == "-" else fill(site["state"], **vals)
                else:
                    state = fill(cfg.get("browsing_state", ""), **vals).strip()
                    if state == "-":
                        state = ""
                
                act = {
                    "details": clip(details),
                    "state": clip(state),
                    "large_image": (site["large_image"] if site and site["large_image"] else large),
                    "large_text": site_name,
                    "activity_type": kind,
                }

                if not site or site["timer"]:
                    act["start"] = site_start(site["match"].lower() if site else (domain or browser))

                act["_src"] = site["name"] if site else (domain or browser)  # nhãn nguồn, dùng cho thông báo nổi
                apply_episode(act, site, title)
                tt = tiktok_info(domain, url)
                apply_tiktok(act, site, tt)
                apply_visuals(act, cfg, domain, vals, url, thumb=(tt or {}).get("thumb"), **_site_kwargs(site))
                return act

    # --- CHỨC NĂNG ĐANG RẢNH ---
    if cfg.get("show_idle", True):
        ci = custom_idle(cfg)
        if ci:  # rảnh tuỳ chỉnh: hiện bằng Client ID khác (Engine tự đổi kết nối theo "_cid")
            act = {
                "details": clip(ci["details"]),
                "state": clip(ci["state"]),
                "large_image": ci["large_image"],  # ảnh phải có trong app của Client ID đó, nên không dùng ảnh mặc định
                "large_text": ci["large_text"],
                "activity_type": TYPE_MAP[ci["type"]],
                "_cid": ci["client_id"],
                "_idle": True,
                "_idle_timer": ci["timer"],
                "_src": "Đang rảnh",
            }
            if ci["large_url"]:
                act["large_url"] = ci["large_url"]
            if ci["name"]:
                act["name"] = ci["name"]
            t0, t1 = parse_ts(ci["start"]), parse_ts(ci["end"])
            if t0 or t1:  # thanh thời gian tuỳ chỉnh thay cho đồng hồ thường
                act["_idle_timer"] = False
                act["start"] = t0 or int(IDLE_SINCE[0] or time.time())
                if t1 and t1 > act["start"]:
                    act["end"] = t1
                act["_tl_sig"] = tl_sig(cfg)
            btns = make_buttons(cfg, ci["buttons"], common_vals("", "", "", "", "", ""))
            if btns:
                act["buttons"] = btns
            return act
        act = {
            "details": clip(cfg.get("idle_details", "Đang rảnh")),
            "state": ">.<",
            "large_image": large,
            "large_text": "",
            "activity_type": ActivityType.LISTENING,
        }
        act["_src"] = "Đang rảnh"
        act["_idle"] = True
        # Thêm nút bấm chung vào trạng thái rảnh
        vals = common_vals("", "", "", "", "", "")
        act.update(visuals(cfg, "", vals, favicon=False))
        return act
    # --------------------------------------

    return None


# ---------------------------------------------------------------- Engine (luồng nền)

class Engine:
    def __init__(self, get_cfg, log):
        self.get_cfg = get_cfg
        self.log = log
        self.thread = None
        self.stop_evt = threading.Event()
        self.rpc = None
        self.rpc_client_id = None
        self.status = "Đã tắt"
        self.current = None
        self.last_sent = None
        self.started_at = 0.0
        self.updates = 0
        self.bad_cid = ""  # Client ID rảnh tuỳ chỉnh bị Discord từ chối -> tạm dùng rảnh mặc định

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def set_status(self, text):
        if text != self.status:
            self.status = text
            self.log(text)

    def start(self):
        if self.running:
            return
        self.stop_evt.clear()
        self.started_at, self.updates = time.time(), 0
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def stop(self):
        if not self.running:
            return
        self.stop_evt.set()
        self.thread.join(timeout=4)

    def _drop_rpc(self, clear=False):
        if self.rpc is not None:
            try:
                if clear:
                    self.rpc.clear()
            except Exception:
                pass
            try:
                self.rpc.close()
            except Exception:
                pass
        self.rpc = None
        self.rpc_client_id = None
        self.last_sent = None

    def _connect(self, cfg, cid=None):
        main_cid = str(cfg["client_id"]).strip()
        cid = str(cid or main_cid).strip()
        if not cid:
            self.set_status("Chưa nhập Client ID (vào tab Cài đặt)")
            return False
        try:
            rpc = Presence(cid)
            rpc.connect()
            self.rpc, self.rpc_client_id = rpc, cid
            self.set_status("Đã kết nối Discord")
            return True
        except Exception as e:
            self.rpc = None
            if isinstance(e, InvalidID) and cid != main_cid:
                self.bad_cid = cid
                self.set_status("Client ID rảnh tuỳ chỉnh không hợp lệ, dùng rảnh mặc định")
                self.log("Client ID rảnh tuỳ chỉnh bị Discord từ chối, tạm dùng rảnh mặc định")
            else:
                self.set_status("Chưa kết nối được Discord (hãy mở app Discord)")
            return False

    def _push(self, act):
        if act is None:
            if self.last_sent is not None:
                self.rpc.clear()
                self.last_sent = None
            return
        sent = self.last_sent
        keys = ("details", "state", "activity_type", "large_image", "large_text", "large_url", "name", "small_image", "small_text", "buttons")
        changed = (
            sent is None
            or any(sent.get(k) != act.get(k) for k in keys)
            or (sent.get("end") != act.get("end") and abs((sent.get("end") or 0) - (act.get("end") or 0)) > 3)
            or abs((sent.get("start") or 0) - (act.get("start") or 0)) > 3
        )
        if changed:
            payload = {k: v for k, v in act.items() if v not in (None, "") and not k.startswith("_")}
            known = set(getattr(getattr(Presence.update, "__code__", None), "co_varnames", ()))
            if known:  # pypresence cũ chưa có name / large_url -> bỏ qua thay vì lỗi
                payload = {k: v for k, v in payload.items() if k not in ("name", "large_url") or k in known}
            self.rpc.update(**payload)
            self.last_sent = dict(act)
            self.updates += 1
            self.log(f"Cập nhật: {act.get('details') or ''} | {act.get('state') or ''}")

    def _run(self):
        self.set_status("Đang khởi động...")
        tl_load()
        try:
            while not self.stop_evt.is_set():
                cfg = self.get_cfg()
                if self.bad_cid and str(cfg.get("idle_custom_client_id", "")).strip() == self.bad_cid:
                    cfg = {**cfg, "idle_custom_enabled": False}  # ID rảnh tuỳ chỉnh bị từ chối -> rảnh mặc định
                try:
                    # dựng activity trước để biết cần kết nối bằng Client ID nào (chính hay của rảnh tuỳ chỉnh)
                    act = build_activity(cfg)
                    want = str((act or {}).get("_cid") or cfg["client_id"]).strip()
                    if act is None and self.rpc is not None:
                        want = self.rpc_client_id  # không có gì để hiện: giữ kết nối, chỉ xoá trạng thái
                    if self.rpc is not None and self.rpc_client_id != want:
                        self._drop_rpc(clear=True)
                        self.log("Đổi sang Client ID của rảnh tuỳ chỉnh" if (act or {}).get("_cid") else "Quay lại Client ID chính")
                        self.stop_evt.wait(0.5)
                    if self.rpc is None and not self._connect(cfg, want):
                        self.current = None
                        self.stop_evt.wait(8)
                        continue
                    tl_beat(cfg)
                    act = tl_apply(act)
                    self.current = act
                    self._push(act)
                except Exception as e:
                    self.log(f"Lỗi: {e!r}")
                    self._drop_rpc()
                    self.current = None
                    self.set_status("Mất kết nối Discord, đang thử lại...")
                try:
                    wait = max(1.0, float(cfg.get("interval_seconds", 5)))
                except Exception:
                    wait = 5.0
                self.stop_evt.wait(wait)
        finally:
            if TL["seen"]:
                tl_save(True)
            self._drop_rpc(clear=True)
            self.current = None
            self.status = "Đã tắt"
            self.log("Đã tắt Presence")


# ---------------------------------------------------------------- Bot Nino (Node.js chạy ngầm)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ASTRAL_RE = re.compile("[\U00010000-\U0010ffff]")  # Tk không vẽ được emoji ngoài BMP trên một số bản Tcl


def bot_clean(line):
    return ASTRAL_RE.sub("", ANSI_RE.sub("", line)).rstrip()


def bot_api(path, data=None, timeout=15):
    """Gọi API nội bộ của bot (127.0.0.1). data=None -> GET, ngược lại POST JSON. Bot tắt -> ném lỗi."""
    url = f"http://127.0.0.1:{BOT_PORT}{path}"
    if data is None:
        req = urllib.request.Request(url)
    else:
        req = urllib.request.Request(
            url, data=json.dumps(data).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST"
        )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"success": False, "error": f"HTTP {e.code}"}


class BotRunner:
    """Chạy bot Nino (node nino.js) như tiến trình con; mọi dòng log của bot đưa vào emit() -> tab 'Log bot'."""

    def __init__(self, emit):
        self.emit = emit
        self.proc = None
        self.job = None
        self.state = "Đã dừng"
        self.started_at = 0.0
        self._busy = False
        self._stopping = False

    @property
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    @property
    def busy(self):
        return self._busy

    @staticmethod
    def find_node():
        cands = [BOT_DIR / "node" / "node.exe"]  # tuỳ chọn: nhét sẵn node.exe vào bot\\node để khỏi cài Node.js
        w = shutil.which("node")
        if w:
            cands.append(Path(w))
        for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(env)
            if base:
                cands += [Path(base) / "nodejs" / "node.exe", Path(base) / "Programs" / "nodejs" / "node.exe"]
        for c in cands:
            if c.exists():
                return str(c)
        return None

    def _spawn(self, args, node):
        env = {**os.environ, "NINO_API_PORT": str(BOT_PORT), "NO_COLOR": "1", "FORCE_COLOR": "0"}
        env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
        return subprocess.Popen(
            args, cwd=str(BOT_DIR), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            env=env, creationflags=CREATE_NO_WINDOW,
        )

    def _pump(self, proc):
        for raw in iter(proc.stdout.readline, b""):
            line = bot_clean(raw.decode("utf-8", "replace"))
            if line:
                self.emit(line)
        return proc.wait()

    def _install(self, node):
        cli = Path(node).parent / "node_modules" / "npm" / "bin" / "npm-cli.js"
        if cli.exists():
            args = [node, str(cli)]
        else:
            npm = shutil.which("npm")
            if not npm:
                self.emit("Lỗi: không tìm thấy npm. Hãy cài lại Node.js bản LTS (https://nodejs.org).")
                return False
            args = [npm]
        self.emit("Lần đầu chạy: đang cài thư viện cho bot (cần internet, có thể mất vài phút)...")
        return self._pump(self._spawn(args + ["install", "--omit=dev", "--no-audit", "--no-fund"], node)) == 0

    @staticmethod
    def _attach_job(proc):
        if win32job is None:
            return None
        try:
            job = win32job.CreateJobObject(None, "")
            info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
            info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
            win32job.AssignProcessToJobObject(job, int(proc._handle))
            return job
        except Exception:
            return None

    def start(self):
        if self.running or self._busy:
            return
        self._busy, self._stopping = True, False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            if not (BOT_DIR / "nino.js").exists():
                self.state = "Thiếu thư mục bot"
                self.emit(f"Lỗi: không thấy {BOT_DIR / 'nino.js'}. Hãy đặt thư mục \"bot\" cạnh app.")
                return
            node = self.find_node()
            if not node:
                self.state = "Chưa cài Node.js"
                self.emit("Lỗi: chưa tìm thấy Node.js. Cài bản LTS tại https://nodejs.org rồi bấm Bật bot lại.")
                return
            if not (BOT_DIR / "node_modules" / "discord.js").exists():
                self.state = "Đang cài thư viện..."
                if not self._install(node):
                    self.state = "Cài thư viện thất bại"
                    self.emit("Lỗi: cài thư viện cho bot thất bại (xem các dòng phía trên).")
                    return
            self.state = "Đang khởi động..."
            proc = self._spawn([node, "nino.js"], node)
            self.proc, self.started_at = proc, time.time()
            self.job = self._attach_job(proc)
            self._busy = False
            self.state = "Đang chạy"
            self.emit(f"Bot đã khởi động (PID {proc.pid})")
            code = self._pump(proc)
            if self._stopping:
                self.state = "Đã dừng"
                self.emit("Bot đã dừng")
            else:
                self.state = f"Bot bị dừng (mã {code})"
                self.emit(f"Lỗi: bot tự dừng với mã thoát {code}")
        except Exception as e:
            self.state = "Lỗi khởi động"
            self.emit(f"Lỗi: {e!r}")
        finally:
            self._busy = False

    def stop(self):
        p = self.proc
        if p is None or p.poll() is not None:
            return
        self._stopping = True
        victims = []
        try:
            root = psutil.Process(p.pid)
            victims = root.children(recursive=True) + [root]
        except Exception:
            pass
        for pr in victims:
            try:
                pr.terminate()
            except Exception:
                pass
        try:
            p.wait(timeout=4)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass

    def restart(self):
        def work():
            self.stop()
            for _ in range(30):
                if not self.running and not self._busy:
                    break
                time.sleep(0.1)
            self.start()

        threading.Thread(target=work, daemon=True).start()


BOT_ERR_RE = re.compile(r"lỗi|error|❌|exception|failed|unhandled", re.I)


# ---------------------------------------------------------------- Khởi động cùng Windows

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def set_autostart(enable: bool):
    import winreg

    if FROZEN:
        cmd = f'"{sys.executable}" --minimized'
    else:
        pyw = Path(sys.executable).with_name("pythonw.exe")
        cmd = f'"{pyw}" "{Path(__file__).resolve()}" --minimized'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enable:
            winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, APP_NAME)
            except FileNotFoundError:
                pass

# ---------------------------------------------------------------- GUI: màu sắc & kiểu dáng

UI_FONT = "Segoe UI"
UI_SEMI = "Segoe UI Semibold"
UI_LIGHT = "Segoe UI Light"
PALETTES = {
    "dark": dict(
        card="#1f1a27", field="#2a2433", hover="#352e41", line="#40374d", text="#f5f0f6", muted="#aaa0b6",
        accent="#ff6f91", accent_hi="#ff89a6", accent_lo="#e4577b", on_accent="#2b0f1b",
        ok="#5dd6a2", warn="#ffbf5e", bad="#ff7a7a", sel="#47293f",
        track="#4a4157", knob_off="#d2c9db",
        watch="#ff6f91", listen="#4fd1b8", play="#ffb454", idle="#b79cff",
    ),
    "light": dict(
        card="#f7f2f5", field="#ffffff", hover="#f0e7ed", line="#e0d5dc", text="#2a2230", muted="#76697f",
        accent="#d63a6c", accent_hi="#e24f7e", accent_lo="#b82d5a", on_accent="#ffffff",
        ok="#177a56", warn="#8f5a0c", bad="#c93636", sel="#fbdbe6",
        track="#c4b6c0", knob_off="#ffffff",
        watch="#d63a6c", listen="#0f7f6c", play="#9c5a05", idle="#7a5ad6",
    ),
}
P = dict(PALETTES["dark"])  # bảng màu đang dùng (đổi chế độ Sáng/Tối thì cập nhật tại chỗ)
GLASS_ALPHA = 0.55  # độ đậm lớp kính (0 = trong suốt, 1 = đặc)
GLASS, SIDE_TEXT, SIDE_MUTED = "#150f1d", "#f6f1f7", "#b6abc2"  # thanh bên luôn tối cho dễ đọc trên mọi ảnh
TALLY = "#241c2e"  # nền đặc của khối trạng thái ở đáy thanh bên
DOT_ON, DOT_WARN, DOT_OFF = "#5dd6a2", "#ffbf5e", "#8b8197"
MARGIN, SIDE_W, NAV_H, HEAD_H, GAP, RADIUS, TALLY_H = 14, 212, 34, 80, 10, 18, 104
HINT_W = 540
CARD_PAD = 8  # khung nội dung nằm lọt vào trong mặt phẳng bo góc
LOG_MAX = 500
LOCAL_KEYS = ("bg_image", "window_size", "seen_version", "mini_pos")  # gắn với máy này, không xuất/nhập
RESAMPLE = getattr(Image, "Resampling", Image).LANCZOS
TRANSPOSE = getattr(Image, "Transpose", Image)

THEMED = []  # các hàm tô lại màu cho widget của Tk thuần (Text, Canvas, Listbox...)


def themed(fn):
    THEMED.append(fn)
    fn()


def retheme():
    for fn in list(THEMED):
        try:
            fn()
        except tk.TclError:
            THEMED.remove(fn)


# ---- hình bo góc khử răng cưa (dùng cho nút, ô nhập, công tắc, các mặt phẳng vẽ vào ảnh nền)

_TKIMG = []  # giữ tham chiếu ảnh Tk, nếu không phần tử ttk sẽ mất hình khi ảnh bị thu hồi


def tkimg(im):
    ph = ImageTk.PhotoImage(im)
    _TKIMG.append(ph)
    return ph


def rr_mask(w, h, r, ss=4):
    """Mặt nạ chữ nhật bo góc đã khử răng cưa (255 = nằm trong hình). Chỉ siêu lấy mẫu ở bốn góc nên nhanh."""
    r = max(0, min(int(r), w // 2, h // 2))
    m = Image.new("L", (w, h), 255)
    if r < 1:
        return m
    big = Image.new("L", (r * ss * 2, r * ss * 2), 0)
    ImageDraw.Draw(big).ellipse((0, 0, r * ss * 2 - 1, r * ss * 2 - 1), fill=255)
    tl = big.resize((r * 2, r * 2), RESAMPLE).crop((0, 0, r, r))
    for c, x, y in (
        (tl, 0, 0),
        (tl.transpose(TRANSPOSE.FLIP_LEFT_RIGHT), w - r, 0),
        (tl.transpose(TRANSPOSE.FLIP_TOP_BOTTOM), 0, h - r),
        (tl.transpose(TRANSPOSE.ROTATE_180), w - r, h - r),
    ):
        m.paste(ImageChops.multiply(m.crop((x, y, x + r, y + r)), c), (x, y))
    return m


def rr_image(w, h, r, fill, outline=None, bg="#000000", ow=1, ss=4):
    """Hình chữ nhật bo góc, góc ngoài tô màu bg (ttk không tự trong suốt được)."""
    W, H = w * ss, h * ss
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    if outline:
        d.rounded_rectangle((0, 0, W - 1, H - 1), r * ss, fill=outline)
        d.rounded_rectangle((ow * ss, ow * ss, W - 1 - ow * ss, H - 1 - ow * ss), max(0, r - ow) * ss, fill=fill)
    else:
        d.rounded_rectangle((0, 0, W - 1, H - 1), r * ss, fill=fill)
    return im.resize((w, h), RESAMPLE)


def mix(c1, c2, t):
    """Pha hai màu #rrggbb, t = 0 giữ c1, t = 1 thành c2."""
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def switch_image(on, bg, hover=False, disabled=False, focus=False, w=40, h=22, pad_r=8, ss=4):
    """Công tắc gạt thay cho ô tick. Phần đệm bên phải (pad_r) để chữ không dính vào."""
    track = P["accent_hi"] if (on and hover) else P["accent"] if on else (P["muted"] if hover else P["track"])
    knob = "#ffffff" if on else P["knob_off"]
    if disabled:
        track, knob = mix(bg, track, 0.35), mix(bg, knob, 0.5)
    W, H = (w + pad_r) * ss, h * ss
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, w * ss - 1, H - 1), H // 2, fill=track)
    if focus:
        d.rounded_rectangle((0, 0, w * ss - 1, H - 1), H // 2, outline=P["text"], width=2 * ss)
    kd, m = (h - 8) * ss, 4 * ss
    x = (w * ss - m - kd) if on else m
    d.ellipse((x, m, x + kd, m + kd), fill=knob)
    return im.resize((w + pad_r, h), RESAMPLE)


def chevron_image(bg, color, w=28, h=20, ss=4):
    im = Image.new("RGB", (w * ss, h * ss), bg)
    d = ImageDraw.Draw(im)
    cx, cy, a = w * ss // 2, h * ss // 2, 4 * ss
    d.line((cx - a, cy - a // 2, cx, cy + a // 2, cx + a, cy - a // 2), fill=color, width=2 * ss, joint="curve")
    return im.resize((w, h), RESAMPLE)


def knob_image(color, bg, d=18, ss=4):
    im = Image.new("RGB", (d * ss, d * ss), bg)
    ImageDraw.Draw(im).ellipse((0, 0, d * ss - 1, d * ss - 1), fill=color)
    return im.resize((d, d), RESAMPLE)


_THEME_BUILT = set()


def _build_theme(st, name):
    """Tạo (một lần cho mỗi chế độ màu) bộ phần tử ttk bằng hình ảnh: nút, ô nhập, công tắc, thanh cuộn, thanh trượt..."""
    c, f, ln, tx, mu, ac = P["card"], P["field"], P["line"], P["text"], P["muted"], P["accent"]
    hv, sel = P["hover"], P["sel"]
    el = st.element_create

    # ---- nút bấm: 4 kiểu, mỗi kiểu có 5 trạng thái. Góc ngoài tô màu nền nơi nút được đặt.
    def button(prefix, fill, hi, lo, dis, outer, outline=None, focus_ring=ac):
        def img(color, ring=None):
            return tkimg(rr_image(36, 36, 9, color, ring or outline, outer, 2 if ring else 1))
        el(prefix + ".bg", "image", img(fill),
           ("disabled", img(dis)), ("pressed", img(lo)), ("active", img(hi)), ("focus", img(fill, focus_ring)),
           border=10, sticky="nswe", width=0, height=0, padding=0)
        st.layout(prefix + ".TButton" if prefix != "Btn" else "TButton", [
            (prefix + ".bg", {"sticky": "nswe", "children": [
                ("Button.padding", {"sticky": "nswe", "children": [("Button.label", {"sticky": "nswe"})]})]})])

    button("Btn", f, hv, ln, mix(c, f, 0.45), c)  # nút thường trên nền thẻ
    button("Accent", ac, P["accent_hi"], P["accent_lo"], mix(c, ac, 0.35), c, focus_ring=tx)
    button("OnField", ln, mix(ln, tx, 0.14), mix(ln, tx, 0.28), mix(f, ln, 0.5), f)  # nút đặt trong mặt phẳng nổi
    button("Tally", ac, P["accent_hi"], P["accent_lo"], mix(TALLY, ac, 0.35), TALLY, focus_ring="#ffffff")
    button("Ghost", "#35293f", "#43364f", "#503f5e", TALLY, TALLY)  # nút nhạt ở khối trạng thái khi Presence đang bật

    # ---- ô nhập chữ / hộp chọn
    def field_imgs(outer):
        return (tkimg(rr_image(36, 36, 9, f, ln, outer)),
                tkimg(rr_image(36, 36, 9, f, ac, outer, 2)),
                tkimg(rr_image(36, 36, 9, mix(outer, f, 0.4), ln, outer)))

    n, fo, di = field_imgs(c)
    el("Entry.bg", "image", n, ("disabled", di), ("focus", fo), border=10, sticky="nswe", width=0, height=0, padding=0)
    st.layout("TEntry", [("Entry.bg", {"sticky": "nswe", "children": [
        ("Entry.padding", {"sticky": "nswe", "children": [("Entry.textarea", {"sticky": "nswe"})]})]})])
    el("Combobox.bg", "image", n, ("disabled", di), ("focus", fo), border=10, sticky="nswe", width=0, height=0, padding=0)
    el("Combobox.chev", "image", tkimg(chevron_image(f, mu)), ("disabled", tkimg(chevron_image(f, ln))), sticky="")
    st.layout("TCombobox", [("Combobox.bg", {"sticky": "nswe", "children": [
        ("Combobox.padding", {"sticky": "nswe", "children": [
            ("Combobox.chev", {"side": "right", "sticky": ""}),
            ("Combobox.textarea", {"sticky": "nswe"})]})]})])

    # ---- công tắc (Checkbutton) và nhãn chọn (Radiobutton kiểu viên thuốc)
    sw = lambda **k: tkimg(switch_image(bg=c, **k))  # noqa: E731
    el("Switch.ind", "image", sw(on=False),
       ("disabled", "selected", sw(on=True, disabled=True)), ("disabled", sw(on=False, disabled=True)),
       ("focus", "selected", sw(on=True, focus=True)), ("focus", sw(on=False, focus=True)),
       ("active", "selected", sw(on=True, hover=True)), ("selected", sw(on=True)),
       ("active", sw(on=False, hover=True)), sticky="")
    st.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
        ("Switch.ind", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})])

    def chip(fill, ring):
        return tkimg(rr_image(36, 36, 14, fill, ring, c))
    el("Chip.bg", "image", chip(f, ln), ("disabled", chip(c, ln)), ("selected", chip(sel, ac)), ("active", chip(hv, mu)),
       border=16, sticky="nswe", width=0, height=0, padding=0)
    st.layout("Chip.TRadiobutton", [("Chip.bg", {"sticky": "nswe", "children": [
        ("Radiobutton.padding", {"sticky": "nswe", "children": [("Radiobutton.label", {"sticky": "nswe"})]})]})])

    # ---- thanh cuộn mảnh (hai biến thể: đặt trên nền thẻ / trên mặt phẳng nổi)
    for outer, pre in ((c, ""), (f, "Field.")):
        thumb_n, thumb_a = (tkimg(rr_image(12, 24, 6, col, None, outer)) for col in (ln, mu))
        trough = tkimg(rr_image(12, 12, 0, outer, None, outer))
        for orient in ("Vertical", "Horizontal"):
            tn, ta = (thumb_n, thumb_a) if orient == "Vertical" else (
                tkimg(im.transpose(TRANSPOSE.TRANSPOSE)) for im in (rr_image(12, 24, 6, ln, None, outer), rr_image(12, 24, 6, mu, None, outer)))
            el(f"{pre}{orient}.Scrollbar.thumb", "image", tn, ("active", ta), ("pressed", ta), border=6, sticky="nswe")
            el(f"{pre}{orient}.Scrollbar.trough", "image", trough, border=0, sticky="nswe")
            st.layout(f"{pre}{orient}.TScrollbar", [(f"{pre}{orient}.Scrollbar.trough", {
                "sticky": "ns" if orient == "Vertical" else "we",
                "children": [(f"{pre}{orient}.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])

    # ---- thanh trượt
    track_h = tkimg(rr_image(24, 6, 3, ln, None, c))
    el("Horizontal.Scale.trough", "image", track_h, border=(3, 0, 3, 0), sticky="we")
    kn = lambda col: tkimg(knob_image(col, c, 20))  # noqa: E731
    el("Horizontal.Scale.slider", "image", kn(ac), ("pressed", kn(P["accent_lo"])), ("active", kn(P["accent_hi"])), sticky="")
    st.layout("Horizontal.TScale", [("Scale.focus", {"expand": "1", "sticky": "nswe", "children": [
        ("Horizontal.Scale.trough", {"expand": "1", "sticky": "nswe", "children": [
            ("Horizontal.Scale.slider", {"side": "left", "sticky": ""})]})]})])

    # ---- mặt phẳng nổi (thẻ hoạt động, thẻ bot, bảng): khung bo góc, các widget con tự dùng nền field
    el("Surface.bg", "image", tkimg(rr_image(48, 48, 14, f, ln, c)), border=16, sticky="nswe", width=0, height=0, padding=0)
    st.layout("Surface.TFrame", [("Surface.bg", {"sticky": "nswe"})])
    el("Hero.bg", "image", tkimg(rr_image(64, 64, 18, f, ln, c)), border=20, sticky="nswe", width=0, height=0, padding=0)
    st.layout("Hero.TFrame", [("Hero.bg", {"sticky": "nswe"})])


def apply_style(root, name):
    P.update(PALETTES.get(name, PALETTES["dark"]))
    st = ttk.Style(root)
    tname = "dp_" + (name if name in PALETTES else "dark")
    if tname not in st.theme_names():
        st.theme_create(tname, parent="clam")
    st.theme_use(tname)
    if tname not in _THEME_BUILT:
        _build_theme(st, tname)
        _THEME_BUILT.add(tname)
    for fname in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(fname).configure(family=UI_FONT, size=10)
        except tk.TclError:
            pass
    c, f, ln, tx, mu, ac = P["card"], P["field"], P["line"], P["text"], P["muted"], P["accent"]
    oa = P["on_accent"]

    st.configure(
        ".", background=c, foreground=tx, fieldbackground=f, bordercolor=ln, lightcolor=c, darkcolor=c,
        troughcolor=f, focuscolor=c, selectbackground=ac, selectforeground=oa, insertcolor=tx,
        font=(UI_FONT, 10),
    )
    st.configure("TFrame", background=c)
    st.configure("Field.TFrame", background=f)  # nền phẳng cho khung con nằm trong mặt phẳng nổi
    st.configure("Surface.TFrame", background=f)
    st.configure("Hero.TFrame", background=f)
    st.configure("TLabel", background=c, foreground=tx)
    st.configure("Muted.TLabel", foreground=mu, font=(UI_FONT, 9))
    st.configure("Title.TLabel", font=(UI_SEMI, 18))
    st.configure("Section.TLabel", font=(UI_SEMI, 11))
    st.configure("Ok.TLabel", foreground=P["ok"])
    st.configure("Bad.TLabel", foreground=P["bad"])
    st.configure("Field.TLabel", background=f)
    st.configure("FieldMuted.TLabel", background=f, foreground=mu, font=(UI_FONT, 9))
    st.configure("FieldTitle.TLabel", background=f, font=(UI_SEMI, 12))
    st.configure("FieldAccent.TLabel", background=f, foreground=ac, font=(UI_SEMI, 10))
    st.configure("FieldIdle.TLabel", background=f, foreground=P["idle"], font=(UI_SEMI, 10))
    st.configure("HeroTitle.TLabel", background=f, font=(UI_SEMI, 16))
    st.configure("HeroTime.TLabel", background=f, font=(UI_LIGHT, 22))
    st.configure("HeroSub.TLabel", background=f, foreground=mu, font=(UI_FONT, 10))

    pad = {"padding": (14, 7)}
    st.configure("TButton", background=c, foreground=tx, padding=(14, 7), relief="flat", width=0, anchor="center", font=(UI_FONT, 10))
    st.map("TButton", foreground=[("disabled", mu)])
    st.configure("OnField.TButton", background=f, foreground=tx, **pad, anchor="center", font=(UI_FONT, 10))
    st.map("OnField.TButton", foreground=[("disabled", mu)])
    st.configure("Accent.TButton", background=c, foreground=oa, padding=(16, 7), anchor="center", font=(UI_SEMI, 10))
    st.map("Accent.TButton", foreground=[("disabled", mix(c, oa, 0.5))])
    st.configure("Tally.TButton", background=TALLY, foreground=P["on_accent"], padding=(14, 8), anchor="center", font=(UI_SEMI, 10))
    st.configure("Ghost.TButton", background=TALLY, foreground=SIDE_TEXT, padding=(14, 8), anchor="center", font=(UI_SEMI, 10))

    st.configure("TEntry", fieldbackground=f, foreground=tx, padding=(8, 6, 8, 6))
    st.configure("TCombobox", fieldbackground=f, background=f, foreground=tx, arrowcolor=tx, padding=(8, 6, 8, 6))
    st.map(
        "TCombobox",
        fieldbackground=[("readonly", f)], foreground=[("readonly", tx)],
        selectbackground=[("readonly", f)], selectforeground=[("readonly", tx)],
    )
    st.configure("TCheckbutton", background=c, foreground=tx, padding=(0, 4))
    st.map("TCheckbutton", background=[("active", c)], foreground=[("disabled", mu)])
    st.configure("TRadiobutton", background=c, foreground=tx, padding=(2, 3))
    st.map("TRadiobutton", background=[("active", c)])
    st.configure("Chip.TRadiobutton", background=f, foreground=tx, padding=(12, 5), font=(UI_FONT, 10))
    st.map("Chip.TRadiobutton", background=[("selected", P["sel"]), ("active", P["hover"])],
           foreground=[("selected", ac), ("disabled", mu)])

    for pre in ("", "Field."):
        for o in ("Vertical", "Horizontal"):
            st.configure(f"{pre}{o}.TScrollbar", background=c if not pre else f)
    st.configure(
        "Treeview", background=f, fieldbackground=f, foreground=tx, bordercolor=f, lightcolor=f, darkcolor=f,
        rowheight=36, relief="flat", borderwidth=0,
    )
    st.map("Treeview", background=[("selected", P["sel"])], foreground=[("selected", tx)])
    st.configure(
        "Treeview.Heading", background=f, foreground=mu, relief="flat", padding=(8, 8), bordercolor=f,
        lightcolor=f, darkcolor=f, font=(UI_SEMI, 9),
    )
    st.map("Treeview.Heading", background=[("active", f)])
    st.configure("Horizontal.TScale", background=c, troughcolor=c)
    st.configure("TSeparator", background=ln)
    st.configure("TLabelframe", background=c, bordercolor=ln, lightcolor=c, darkcolor=c)
    st.configure("TLabelframe.Label", background=c, foreground=tx, font=(UI_SEMI, 10))
    st.configure("ComboboxPopdownFrame", background=ln, borderwidth=1, relief="solid")

    root.option_add("*TCombobox*Listbox.background", f)
    root.option_add("*TCombobox*Listbox.foreground", tx)
    root.option_add("*TCombobox*Listbox.selectBackground", P["sel"])
    root.option_add("*TCombobox*Listbox.selectForeground", tx)
    root.option_add("*TCombobox*Listbox.font", (UI_FONT, 10))
    root.option_add("*TCombobox*Listbox.relief", "flat")


# ---------------------------------------------------------------- GUI: hàm phụ

def default_icon():
    img = Image.new("RGB", (64, 64), "#ff6f91")
    d = ImageDraw.Draw(img)
    d.ellipse((14, 14, 50, 50), fill="white")
    return img


def resource_path(name):
    """File đi kèm app: cạnh exe / main.py, hoặc nằm trong gói PyInstaller (--add-data)."""
    for base in (BASE_DIR, Path(getattr(sys, "_MEIPASS", BASE_DIR))):
        p = base / name
        if p.exists():
            return p
    return BASE_DIR / name


def make_icon():
    """Biểu tượng app: lấy từ app.ico; không có file (hoặc lỗi) thì dùng hình vẽ mặc định."""
    p = resource_path(ICON_FILE)
    if p.exists():
        try:
            with Image.open(p) as im:
                try:
                    im.size = max(im.ico.sizes())  # file .ico nhiều cỡ: lấy cỡ lớn nhất cho nét
                except Exception:
                    pass
                return im.convert("RGBA")
        except Exception:
            pass
    return default_icon()


def cover_resize(img, w, h, fast=False):
    """Phóng/cắt ảnh cho vừa kín khung w×h (giữ tỉ lệ, cắt phần thừa ở giữa).
    fast=True: dùng thuật toán nhanh (cho ảnh nền vẽ lại khi đổi kích thước cửa sổ)."""
    iw, ih = img.size
    s = max(w / iw, h / ih)
    nw, nh = max(w, round(iw * s)), max(h, round(ih * s))
    if fast:
        img = img.resize((nw, nh), Image.BILINEAR, reducing_gap=2.0)
    else:
        img = img.resize((nw, nh), RESAMPLE)
    left, top = (nw - w) // 2, (nh - h) // 2
    return img.crop((left, top, left + w, top + h))


def gradient_image(w, h):
    """Nền mặc định: hoàng hôn tím mận, có vệt hồng ở góc dưới bên phải."""
    gy = Image.linear_gradient("L").resize((w, h), RESAMPLE)
    gx = Image.linear_gradient("L").rotate(90, expand=True).resize((w, h), RESAMPLE)
    mask = ImageChops.add(gy, gx, scale=2.0)
    base = Image.composite(Image.new("RGB", (w, h), "#120d19"), Image.new("RGB", (w, h), "#34235a"), mask)
    glow = ImageChops.invert(Image.radial_gradient("L")).resize((int(w * 1.1), int(h * 1.3)), RESAMPLE)
    layer = Image.new("L", (w, h), 0)
    layer.paste(glow.point(lambda v: int(v * 0.38)), (int(w * 0.45), int(h * 0.35)))
    return Image.composite(Image.new("RGB", (w, h), "#ff6f91"), base, layer)


def fmt_dur(sec):
    sec = int(sec)
    h, m = sec // 3600, sec % 3600 // 60
    if h:
        return f"{h} giờ {m} phút"
    if m:
        return f"{m} phút"
    return f"{sec} giây"


def make_section(parent, title, hint=None, wrap=HINT_W):
    """Một nhóm trong trang: tiêu đề + (gợi ý) + khung chứa. Nhóm cách nhau bằng khoảng trắng, không bọc thẻ."""
    box = ttk.Frame(parent)
    box.pack(fill="x", pady=(0, 22))
    ttk.Label(box, text=title, style="Section.TLabel").pack(anchor="w")
    if hint:
        ttk.Label(box, text=hint, style="Muted.TLabel", wraplength=wrap, justify="left").pack(anchor="w", pady=(3, 0))
    body = ttk.Frame(box)
    body.pack(fill="x", pady=(10, 0))
    return body


# ---- các mặt phẳng bo góc vẽ thẳng vào ảnh nền, và hình nhỏ dùng trong giao diện

def panel_boxes(W, H):
    cx = MARGIN * 2 + SIDE_W
    return dict(
        side=(MARGIN, MARGIN, MARGIN + SIDE_W, H - MARGIN),
        head=(cx, MARGIN, W - MARGIN, MARGIN + HEAD_H),
        card=(cx, MARGIN + HEAD_H + GAP, W - MARGIN, H - MARGIN),
        tally=(MARGIN + 10, H - MARGIN - 10 - TALLY_H, MARGIN + SIDE_W - 10, H - MARGIN - 10),
    )


def _ring(img, box, r, color, opacity):
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    inner = Image.new("L", (w, h), 0)
    inner.paste(rr_mask(w - 2, h - 2, max(0, r - 1)), (1, 1))
    ring = ImageChops.subtract(rr_mask(w, h, r), inner).point(lambda v: int(v * opacity))
    img.paste(Image.new("RGB", (w, h), color), (x0, y0), ring)


def glass_panel(img, box, r, tint, alpha, blur=10):
    """Lớp kính: làm mờ phần ảnh nền phía sau rồi phủ màu, để chữ luôn đọc được trên mọi ảnh."""
    x0, y0, x1, y1 = box
    panel = img.crop(box).filter(ImageFilter.GaussianBlur(blur))
    lum = panel.convert("L").resize((1, 1), Image.BOX).getpixel((0, 0)) / 255  # ảnh nền càng sáng, kính càng đậm
    alpha = min(0.9, max(alpha, alpha + (lum - 0.3) * 0.75))
    panel = Image.blend(panel, Image.new("RGB", panel.size, tint), alpha)
    img.paste(panel, (x0, y0), rr_mask(x1 - x0, y1 - y0, r))
    _ring(img, box, r, "#ffffff", 0.10)


def solid_panel(img, box, r, fill, ring_color, ring_opacity=1.0):
    x0, y0, x1, y1 = box
    img.paste(Image.new("RGB", (x1 - x0, y1 - y0), fill), (x0, y0), rr_mask(x1 - x0, y1 - y0, r))
    _ring(img, box, r, ring_color, ring_opacity)


def art_tile(img, w, h=None, radius=14, bg=None):
    """Ảnh cắt vừa khung w×h và bo góc."""
    h = h or w
    out = Image.new("RGB", (w, h), bg or P["field"])
    out.paste(cover_resize(img.convert("RGB"), w, h), (0, 0), rr_mask(w, h, radius))
    return out


def kind_key(text):
    """Từ chữ ở nhãn loại hoạt động ("Đang xem", "Đang nghe · rảnh"...) suy ra khoá màu."""
    t = text or ""
    if "rảnh" in t:
        return "idle"
    for head, key in (("Đang xem", "watch"), ("Đang nghe", "listen"), ("Đang chơi", "play")):
        if t.startswith(head):
            return key
    return None


def kind_color(text):
    key = kind_key(text)
    return P[key] if key else P["muted"]


def kind_tile(key, size=76, ss=4):
    """Ô ảnh giữ chỗ khi nguồn không có ảnh: nền pha màu loại hoạt động + một ký hiệu vẽ tay."""
    col = P[key] if key else P["muted"]
    S = size * ss
    im = Image.new("RGB", (S, S), P["field"])
    ImageDraw.Draw(im).rounded_rectangle((0, 0, S - 1, S - 1), 16 * ss, fill=mix(P["field"], col, 0.16))
    d = ImageDraw.Draw(im)
    u = S / 76
    if key == "watch":  # tam giác phát
        d.polygon([(30 * u, 24 * u), (30 * u, 52 * u), (54 * u, 38 * u)], fill=col)
    elif key == "listen":  # thanh equalizer
        for i, hh in enumerate((16, 30, 22, 36)):
            x = (22 + i * 9) * u
            d.rounded_rectangle((x, (56 - hh) * u, x + 5 * u, 56 * u), 2 * u, fill=col)
    elif key == "play":  # kim cương
        d.polygon([(38 * u, 20 * u), (56 * u, 38 * u), (38 * u, 56 * u), (20 * u, 38 * u)], fill=col)
    elif key == "idle":  # trăng khuyết
        d.ellipse((22 * u, 20 * u, 56 * u, 54 * u), fill=col)
        d.ellipse((32 * u, 15 * u, 62 * u, 45 * u), fill=mix(P["field"], col, 0.16))
    else:  # đang tắt: vòng tròn rỗng
        d.ellipse((24 * u, 24 * u, 52 * u, 52 * u), outline=col, width=int(3 * u))
    return im.resize((size, size), RESAMPLE)


def fmt_clock(sec):
    m, s = divmod(max(0, int(sec)), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def button_rows(parent, buttons, start_row=0, label_w=16, url_w=40):
    """Vẽ 2 hàng nhập nút bấm (chữ + link) bằng grid; trả về list (StringVar chữ, StringVar link)."""
    ttk.Label(parent, text="Chữ trên nút (≤32 ký tự)", style="Muted.TLabel").grid(row=start_row, column=1, sticky="w")
    ttk.Label(parent, text="Link (http:// hoặc https://)", style="Muted.TLabel").grid(row=start_row, column=2, sticky="w")
    out = []
    for i, b in enumerate(norm_buttons(buttons)):
        lv, uv = tk.StringVar(value=b["label"]), tk.StringVar(value=b["url"])
        r = start_row + 1 + i
        ttk.Label(parent, text=f"Nút {i + 1}").grid(row=r, column=0, sticky="w", pady=3, padx=(0, 10))
        ttk.Entry(parent, textvariable=lv, width=label_w).grid(row=r, column=1, sticky="w", pady=3, padx=(0, 8))
        ttk.Entry(parent, textvariable=uv, width=url_w).grid(row=r, column=2, sticky="w", pady=3)
        out.append((lv, uv))
    return out


def read_button_vars(vars_):
    return [{"label": lv.get().strip(), "url": uv.get().strip()} for lv, uv in vars_]


def check_buttons(buttons, parent):
    """Kiểm tra nút nhập tay; hiện cảnh báo và trả False nếu sai."""
    for i, b in enumerate(buttons, start=1):
        if not b["label"] and not b["url"]:
            continue
        msg = None
        if not b["label"] or not b["url"]:
            msg = f"Nút {i} cần có cả chữ và link (hoặc để trống cả hai)."
        elif len(b["label"]) > 32:
            msg = f"Chữ trên nút {i} dài quá 32 ký tự."
        elif len(b["url"]) > 512:
            msg = f"Link của nút {i} dài quá 512 ký tự."
        elif not b["url"].lower().startswith(("http://", "https://", "{")):
            msg = f"Link của nút {i} phải bắt đầu bằng http:// hoặc https://."
        if msg:
            messagebox.showwarning("Nút bấm", msg, parent=parent)
            return False
    return True


class ScrollFrame(ttk.Frame):
    """Khung cuộn dọc (tự ẩn thanh cuộn khi nội dung vừa). Đặt widget vào self.body."""

    def __init__(self, parent):
        super().__init__(parent)
        self.cv = tk.Canvas(self, highlightthickness=0, bd=0, yscrollincrement=24)
        themed(lambda: self.cv.configure(bg=P["card"]))
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.cv.configure(yscrollcommand=self.sb.set)
        self.body = ttk.Frame(self.cv)
        self._win = self.cv.create_window(0, 0, window=self.body, anchor="nw")
        self._sb_shown = False
        self.cv.pack(side="left", fill="both", expand=True)
        self.body.bind("<Configure>", lambda e: self._sync())
        self.cv.bind("<Configure>", self._on_cv)

    def _on_cv(self, e):
        self.cv.itemconfigure(self._win, width=e.width)
        self._sync()

    def _sync(self):
        need_h = self.body.winfo_reqheight()
        self.cv.configure(scrollregion=(0, 0, max(1, self.cv.winfo_width()), need_h))
        need = need_h > self.cv.winfo_height() > 1
        if need and not self._sb_shown:
            self.sb.pack(side="right", fill="y")
            self._sb_shown = True
        elif not need and self._sb_shown:
            self.sb.pack_forget()
            self._sb_shown = False
            self.cv.yview_moveto(0)

    def scroll(self, n):
        if self._sb_shown:
            self.cv.yview_scroll(n, "units")


# ---------------------------------------------------------------- Hộp thoại sửa trang web

class SiteDialog(tk.Toplevel):
    def __init__(self, parent, site=None):
        super().__init__(parent)
        self.title("Sửa trang web" if site else "Thêm trang web")
        self.configure(bg=P["card"])
        self.resizable(False, False)
        self.transient(parent)
        self.result = None
        s = site or new_site("", "")

        self.v_match = tk.StringVar(value=s["match"])
        self.v_name = tk.StringVar(value=s["name"])
        self.v_type = tk.StringVar(value=TYPE_LABEL[s["type"]])
        self.v_details = tk.StringVar(value=s["details"])
        self.v_state = tk.StringVar(value=s["state"])
        self.v_image = tk.StringVar(value=s["large_image"])
        self.v_domain = tk.StringVar(value=s.get("domain", ""))
        self.v_timer = tk.BooleanVar(value=s["timer"])
        self.v_enabled = tk.BooleanVar(value=s["enabled"])
        self.v_fav = tk.BooleanVar(value=s.get("favicon", True))
        self.v_nobtn = tk.BooleanVar(value=s.get("buttons_off", False))

        f = ttk.Frame(self, padding=22)
        f.pack(fill="both", expand=True)
        rows = [
            ("Từ khoá nhận diện *", ttk.Entry(f, textvariable=self.v_match, width=42)),
            ("Tên hiển thị", ttk.Entry(f, textvariable=self.v_name, width=42)),
            ("Kiểu hoạt động", ttk.Combobox(f, textvariable=self.v_type, values=list(LABEL_TYPE), state="readonly", width=39)),
            ("Dòng 1", ttk.Entry(f, textvariable=self.v_details, width=42)),
            ("Dòng 2", ttk.Entry(f, textvariable=self.v_state, width=42)),
            ("Ảnh lớn (tuỳ chọn)", ttk.Entry(f, textvariable=self.v_image, width=42)),
            ("Tên miền (lấy favicon)", ttk.Entry(f, textvariable=self.v_domain, width=42)),
        ]
        for i, (label, widget) in enumerate(rows):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky="w", pady=4, padx=(0, 14))
            widget.grid(row=i, column=1, sticky="w", pady=4)
        checks = ttk.Frame(f)
        checks.grid(row=7, column=1, sticky="w", pady=(6, 0))
        ttk.Checkbutton(checks, text="Hiện đồng hồ / thanh thời gian", variable=self.v_timer).pack(anchor="w")
        ttk.Checkbutton(checks, text="Lấy favicon cho trang này", variable=self.v_fav).pack(anchor="w")
        ttk.Checkbutton(checks, text="Bật trang này", variable=self.v_enabled).pack(anchor="w")

        ttk.Label(f, text="Nút bấm riêng (trống = dùng nút chung)", style="Section.TLabel").grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(16, 0)
        )
        ttk.Separator(f).grid(row=9, column=0, columnspan=2, sticky="ew", pady=(4, 8))
        bf = ttk.Frame(f)
        bf.grid(row=10, column=0, columnspan=2, sticky="w")
        self.bvars = button_rows(bf, s.get("buttons"), label_w=16, url_w=34)
        ttk.Checkbutton(bf, text="Không hiện nút nào cho trang này", variable=self.v_nobtn).grid(
            row=4, column=0, columnspan=3, sticky="w", pady=(4, 0)
        )

        ttk.Label(
            f, style="Muted.TLabel", justify="left", wraplength=560,
            text=(
                "Từ khoá: một đoạn chữ trong tiêu đề tab / tên bài / tên miền (không phân biệt hoa thường). "
                "Dòng 1, 2 để trống = dùng mặc định; nhập dấu - ở dòng 2 để ẩn dòng đó.\n"
                "Dùng được {title} {artist} {site} {domain} {url}; trong link thêm được {title_q} {artist_q} (đã mã hoá). "
                "Tên miền để trống = tự lấy từ thanh địa chỉ / từ khoá."
            ),
        ).grid(row=11, column=0, columnspan=2, sticky="w", pady=(14, 0))

        btns = ttk.Frame(f)
        btns.grid(row=12, column=0, columnspan=2, sticky="e", pady=(16, 0))
        ttk.Button(btns, text="Huỷ", command=self.destroy).pack(side="right", padx=(8, 0))
        ttk.Button(btns, text="Lưu", style="Accent.TButton", command=self.ok).pack(side="right")

        self.bind("<Return>", lambda e: self.ok())
        self.bind("<Escape>", lambda e: self.destroy())
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        self.wait_window()

    def ok(self):
        match = self.v_match.get().strip()
        if not match:
            messagebox.showwarning("Thiếu thông tin", "Hãy nhập từ khoá nhận diện.", parent=self)
            return
        buttons = read_button_vars(self.bvars)
        if not check_buttons(buttons, self):
            return
        self.result = new_site(
            match,
            self.v_name.get().strip() or match,
            LABEL_TYPE.get(self.v_type.get(), "watching"),
            self.v_enabled.get(),
            self.v_state.get().strip(),
            self.v_details.get().strip(),
            self.v_image.get().strip(),
            self.v_timer.get(),
            domain=clean_domain(self.v_domain.get()),
            favicon=self.v_fav.get(),
            buttons=buttons,
            buttons_off=self.v_nobtn.get(),
        )
        self.destroy()


# ---------------------------------------------------------------- Thông báo nổi & cửa sổ thu nhỏ

def no_focus_style(win, click_through=True):
    """Cửa sổ không cướp focus, không hiện ở thanh tác vụ (và, nếu muốn, chuột bấm xuyên qua)."""
    try:
        wid = win.winfo_id()
        hwnd = win32gui.GetParent(wid) or wid
        ex = win32gui.GetWindowLong(hwnd, -20)  # GWL_EXSTYLE
        ex |= 0x08000000 | 0x00000080  # WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        if click_through:
            ex |= 0x00080000 | 0x00000020  # WS_EX_LAYERED | WS_EX_TRANSPARENT
        win32gui.SetWindowLong(hwnd, -20, ex)
    except Exception:
        pass


class Toast:
    """Dòng chữ nhỏ nổi trên màn hình (không phải thông báo của Windows): mờ dần hiện ra, đứng vài giây rồi mờ dần biến mất.
    Không cướp focus và chuột bấm xuyên qua, nên không làm phiền khi đang chơi game / làm việc."""

    SHOW_MS = 3200  # thời gian đứng yên
    TOP = 28  # cách mép trên màn hình (px)
    ALPHA = 0.92
    _cur = None

    @classmethod
    def show(cls, root, text):
        if cls._cur is not None:
            cls._cur.close()
        try:
            cls._cur = cls(root, text)
        except tk.TclError:
            cls._cur = None

    def __init__(self, root, text):
        self.root, self.job = root, None
        w = self.win = tk.Toplevel(root)
        w.withdraw()
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.0)
        w.configure(bg="#4a3d57")
        box = tk.Frame(w, bg=GLASS)
        box.pack(padx=1, pady=1)
        tk.Label(box, text="●", fg=P["accent"], bg=GLASS, font=(UI_FONT, 8)).pack(side="left", padx=(12, 0), pady=6)
        tk.Label(box, text=text, fg=SIDE_TEXT, bg=GLASS, font=(UI_FONT, 10)).pack(side="left", padx=(8, 14), pady=6)
        w.update_idletasks()
        x = (w.winfo_screenwidth() - w.winfo_reqwidth()) // 2
        w.geometry(f"+{max(0, x)}+{self.TOP}")
        w.deiconify()
        w.update_idletasks()
        no_focus_style(w)
        self._anim([self.ALPHA * i / 6 for i in range(1, 7)], self._hold)

    def _anim(self, alphas, then):
        if not alphas:
            then()
            return
        try:
            self.win.attributes("-alpha", alphas[0])
        except tk.TclError:
            return
        self.job = self.root.after(30, lambda: self._anim(alphas[1:], then))

    def _hold(self):
        self.job = self.root.after(
            self.SHOW_MS, lambda: self._anim([self.ALPHA * i / 10 for i in range(9, -1, -1)], self.close)
        )

    def close(self):
        if self.job:
            try:
                self.root.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if Toast._cur is self:
            Toast._cur = None


class MiniWindow(tk.Toplevel):
    """Cửa sổ thu nhỏ: gọn, luôn nằm trên cùng, chỉ hiện trạng thái đang hiển thị + nút Bật / Tắt.
    Kéo bằng chuột để đổi chỗ; bấm đúp hoặc bấm "Mở rộng" để quay lại cửa sổ lớn."""

    W = 300

    def __init__(self, parent, pos, on_idle, on_expand, on_moved):
        super().__init__(parent)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=P["line"])
        self._on_moved, self._drag = on_moved, None
        card = P["card"]

        box = tk.Frame(self, bg=card)
        box.pack(fill="both", expand=True, padx=1, pady=1)
        top = tk.Frame(box, bg=card)
        top.pack(fill="x", padx=12, pady=(10, 0))
        self.dot = tk.Label(top, text="●", bg=card, fg=DOT_OFF, font=(UI_FONT, 9))
        self.dot.pack(side="left")
        self.lbl_type = tk.Label(top, text="", bg=card, fg=P["accent"], font=(UI_SEMI, 9))
        self.lbl_type.pack(side="left", padx=(6, 0))
        self.lbl_details = tk.Label(box, text="", bg=card, fg=P["text"], font=(UI_SEMI, 11), anchor="w")
        self.lbl_details.pack(fill="x", padx=14, pady=(6, 0))
        self.lbl_state = tk.Label(box, text=" ", bg=card, fg=P["muted"], font=(UI_FONT, 9), anchor="w")
        self.lbl_state.pack(fill="x", padx=14)
        bar = tk.Frame(box, bg=card)
        bar.pack(fill="x", padx=12, pady=10)
        self.btn_idle = ttk.Button(bar, text="Chuyển sang rảnh", style="Accent.TButton", command=on_idle)
        self.btn_idle.pack(side="left")
        ttk.Button(bar, text="Mở rộng", command=on_expand).pack(side="right")

        for w in (self, box, top, self.dot, self.lbl_type, self.lbl_details, self.lbl_state, bar):
            w.bind("<ButtonPress-1>", self._press)
            w.bind("<B1-Motion>", self._move)
            w.bind("<ButtonRelease-1>", self._release)
            w.bind("<Double-Button-1>", lambda e: on_expand())

        self.update_idletasks()
        h = self.winfo_reqheight()
        x, y = self._start_pos(pos, h)
        self.geometry(f"{self.W}x{h}+{x}+{y}")
        self.deiconify()
        self.update_idletasks()
        no_focus_style(self, click_through=False)

    def _start_pos(self, pos, h):
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        x, y = sw - self.W - 24, sh - h - 80  # mặc định: góc dưới bên phải, trên thanh tác vụ
        m = re.fullmatch(r"\+(-?\d+)\+(-?\d+)", pos or "")
        if m:
            x, y = int(m.group(1)), int(m.group(2))
        try:  # giữ cửa sổ trong vùng nhìn thấy (kể cả khi dùng nhiều màn hình / đổi độ phân giải)
            vx, vy, vw, vh = (win32api.GetSystemMetrics(i) for i in (76, 77, 78, 79))
            x, y = min(max(x, vx), vx + vw - self.W), min(max(y, vy), vy + vh - h)
        except Exception:
            pass
        return x, y

    def _press(self, e):
        self._drag = (e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _move(self, e):
        if self._drag:
            self.geometry(f"+{e.x_root - self._drag[0]}+{e.y_root - self._drag[1]}")

    def _release(self, _e):
        if self._drag:
            self._drag = None
            self._on_moved(f"+{self.winfo_x()}+{self.winfo_y()}")

    @staticmethod
    def _cut(text, n):
        text = " ".join((text or "").split())
        return text if len(text) <= n else text[: n - 1] + "…"

    def update_state(self, running, color, kind_text, details, state, forced=False):
        self.dot.config(fg=color)
        self.lbl_type.config(text=kind_text, fg=kind_color(kind_text))
        self.lbl_details.config(text=self._cut(details, 32))
        self.lbl_state.config(text=self._cut(state, 46) or " ")
        self.btn_idle.config(
            text="Thoát rảnh" if forced else "Chuyển sang rảnh",
            style="TButton" if forced else "Accent.TButton",
            state="normal" if running else "disabled",
        )


# ---------------------------------------------------------------- Cửa sổ chính

# (khoá, tên trên thanh bên, mô tả dưới tiêu đề, khoảng cách phía trên)
PAGES = [
    ("home", "Tổng quan", "Trạng thái đang hiện trên Discord và các công tắc nhanh", 0),
    ("sites", "Trang web", "Nguồn được nhận diện. Bấm đúp một dòng để sửa", 0),
    ("visual", "Favicon & nút", "Ảnh nhỏ theo từng trang và nút bấm dưới thẻ", 0),
    ("block", "Chặn từ khoá", "Tab hoặc bài hát chứa từ này sẽ không hiện lên Discord", 0),
    ("idle", "Trạng thái rảnh", "Rảnh mặc định, rảnh tuỳ chỉnh bằng Client ID khác, công tắc nhanh", 0),
    ("look", "Giao diện", "Ảnh nền và màu sắc của app", 12),
    ("settings", "Cài đặt", "Kết nối, nội dung hiển thị và hành vi của app", 0),
    ("bot", "Bot Nino", "Bật / tắt bot Discord và mở dashboard", 12),
    ("botlog", "Log bot", "Nhật ký chạy của bot (thay cho trang dashboard cũ)", 0),
    ("log", "Hoạt động", "Những gì app vừa làm", 12),
    ("changelog", "Nhật ký update", "Lịch sử các lần cập nhật", 0),
]
ACT_KIND = {v: k for k, v in TYPE_MAP.items()}
KIND_LABEL = {"add": "Thêm", "fix": "Sửa", "change": "Đổi", "remove": "Bỏ"}


class MainWindow:
    def __init__(self, root: tk.Tk, start_hidden: bool):
        self.root = root
        self.cfg = load_config()
        self.logq = queue.Queue()
        self.engine = Engine(lambda: self.cfg, lambda m: self.logq.put((time.strftime("%H:%M:%S"), m)))
        self.botq = queue.Queue()
        self.bot = BotRunner(lambda m: self.botq.put((time.strftime("%H:%M:%S"), m)))
        self._chan_ids = []
        self.tray = None
        self._photos, self._icon_key, self._btn_key = {}, None, ()
        self._tray_tip = ""
        self._bg_src = self._cover = self._cover_key = self._bg_photo = self._bg_thumb = None
        self._blurred = self._blur_key = None
        self._resize_job = self._save_job = None
        self._flashers, self._flash_jobs = {}, {}
        self.pages, self.nav = {}, {}
        self.cur, self._hover = None, None
        self.mini = None
        self._toast_key, self._toast_at = None, 0.0

        root.title(f"Discord Presence {APP_VERSION}")
        root.geometry(self.cfg.get("window_size") or "960x680")
        root.minsize(900, 680)
        self._icon_img = ImageTk.PhotoImage(make_icon())
        root.iconphoto(True, self._icon_img)
        try:  # .ico nhiều cỡ cho tiêu đề cửa sổ / thanh tác vụ
            if resource_path(ICON_FILE).exists():
                root.iconbitmap(str(resource_path(ICON_FILE)))
        except Exception:
            pass
        apply_style(root, self.cfg["theme"])

        self.canvas = tk.Canvas(root, highlightthickness=0, bd=0, bg="#14151b")
        self.canvas.pack(fill="both", expand=True)
        self._bg_item = self.canvas.create_image(0, 0, anchor="nw")
        self.build_sidebar()
        self.build_card()
        self.build_home()
        self.build_sites()
        self.build_visual()
        self.build_block()
        self.build_idle()
        self.build_look()
        self.build_settings()
        self.build_bot()
        self.build_botlog()
        self.build_log()
        self.build_changelog()

        self._load_bg()
        self.sync_from_cfg()
        self.show_page("home")
        self.canvas.bind("<Configure>", self.on_resize)
        root.bind_all("<MouseWheel>", self.on_wheel)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.start_tray()
        if start_hidden and self.cfg["minimize_to_tray"]:
            root.withdraw()
        if self.cfg["auto_start_presence"]:
            self.engine.start()
        if self.cfg.get("bot_auto_start"):
            self.bot.start()
        self.tick()

    # ------------------------------------------------------------ khung: thanh bên + thẻ nội dung
    def build_sidebar(self):
        cv, x = self.canvas, MARGIN
        logo = make_icon().resize((34, 34), RESAMPLE).convert("RGBA")
        logo.putalpha(rr_mask(34, 34, 10))
        self._logo = ImageTk.PhotoImage(logo)
        cv.create_image(x + 18, MARGIN + 18, image=self._logo, anchor="nw")
        cv.create_text(x + 62, MARGIN + 19, text="Discord Presence", anchor="nw", fill=SIDE_TEXT, font=(UI_SEMI, 11))
        cv.create_text(x + 62, MARGIN + 41, text=f"Phiên bản {APP_VERSION}", anchor="nw", fill=SIDE_MUTED, font=(UI_FONT, 8))

        def pill(w, h, r, rgb, alpha):
            im = Image.new("RGBA", (w, h), rgb + (0,))
            im.putalpha(rr_mask(w, h, r).point(lambda v: int(v * alpha)))
            return ImageTk.PhotoImage(im)

        def solid(w, h, r, color):
            im = Image.new("RGBA", (w, h), color)
            im.putalpha(rr_mask(w, h, r))
            return ImageTk.PhotoImage(im)

        self._pill_act = pill(SIDE_W - 16, NAV_H, 10, (255, 111, 145), 0.22)
        self._pill_hov = pill(SIDE_W - 16, NAV_H, 10, (255, 255, 255), 0.07)
        self._pill_dot = solid(6, 6, 3, "#ff6f91")
        self._pill_new = solid(34, 17, 8, "#ffbf5e")

        y = MARGIN + 78
        for key, label, _sub, gap in PAGES:
            y += gap
            # Nền chỉ hiện khi đang chọn / rê chuột; việc bấm được xử lý theo toạ độ (xem nav_at)
            bg = cv.create_image(x + 8, y, image=self._pill_hov, anchor="nw", state="hidden")
            bar = cv.create_image(x + 20, y + NAV_H / 2 - 3, image=self._pill_dot, anchor="nw", state="hidden")
            txt = cv.create_text(x + 36, y + NAV_H / 2, text=label, anchor="w", fill=SIDE_MUTED, font=(UI_FONT, 10))
            badge_bg = cv.create_image(x + SIDE_W - 16 - 34, y + NAV_H / 2 - 8, image=self._pill_new, anchor="nw", state="hidden")
            badge = cv.create_text(x + SIDE_W - 16 - 17, y + NAV_H / 2, text="Mới", anchor="center", fill="#2b1a05",
                                   font=(UI_SEMI, 8), state="hidden")
            self.nav[key] = dict(bg=bg, bar=bar, txt=txt, badge=badge, badge_bg=badge_bg,
                                 box=(x + 8, y, x + SIDE_W - 8, y + NAV_H))
            y += NAV_H + 2
        cv.bind("<Motion>", self.on_motion)
        cv.bind("<Leave>", lambda e: self.nav_hover(None))
        cv.bind("<Button-1>", self.on_click)

        self._sep = cv.create_line(0, 0, 0, 0, state="hidden")
        self._dot = cv.create_oval(0, 0, 0, 0, fill=DOT_OFF, outline="")
        self._status_txt = cv.create_text(0, 0, anchor="nw", width=SIDE_W - 66, fill=SIDE_TEXT, font=(UI_FONT, 9), text="Đã tắt")
        self.btn_toggle = ttk.Button(cv, text="Bật Presence", style="Tally.TButton", command=self.toggle_engine)
        self._btn_win = cv.create_window(0, 0, window=self.btn_toggle, anchor="nw", width=SIDE_W - 44, height=36)

    def build_card(self):
        # mặt phẳng nội dung bo góc được vẽ vào ảnh nền (render_bg); khung này nằm lọt bên trong nó
        self.card_border = tk.Frame(self.canvas)
        themed(lambda: self.card_border.configure(bg=P["card"]))
        self._card_win = self.canvas.create_window(0, 0, window=self.card_border, anchor="nw")
        card = ttk.Frame(self.card_border)
        card.pack(fill="both", expand=True)
        cx = MARGIN * 2 + SIDE_W
        self._title = self.canvas.create_text(cx + 26, MARGIN + 13, anchor="nw", fill=SIDE_TEXT, font=(UI_SEMI, 18))
        self._sub = self.canvas.create_text(cx + 26, MARGIN + 47, anchor="nw", fill=SIDE_MUTED, font=(UI_FONT, 10))
        self.host = ttk.Frame(card, padding=(20, 16, 14, 12))
        self.host.pack(fill="both", expand=True)
        self.host.columnconfigure(0, weight=1)
        self.host.rowconfigure(0, weight=1)

    def page(self, key):
        f = ttk.Frame(self.host)
        f.grid(row=0, column=0, sticky="nsew")
        self.pages[key] = f
        return f

    def scroll_page(self, key, save_cmd=None, save_text="Lưu thay đổi"):
        """Trang cuộn được; nếu có save_cmd thì có thanh 'Lưu' cố định ở đáy. Trả về khung chứa nội dung."""
        page = self.page(key)
        if save_cmd:
            bar = ttk.Frame(page)
            bar.pack(side="bottom", fill="x", pady=(12, 0))
            ttk.Button(bar, text=save_text, style="Accent.TButton", command=save_cmd).pack(side="left")
            lbl = ttk.Label(bar, text="", style="Ok.TLabel")
            lbl.pack(side="left", padx=14)
            self._flashers[key] = lbl
            ttk.Separator(page).pack(side="bottom", fill="x")
        sf = ScrollFrame(page)
        sf.pack(fill="both", expand=True)
        return sf.body

    def flash(self, key, text):
        """Báo nhỏ cạnh nút Lưu, tự tắt sau 2,5 giây."""
        lbl = self._flashers.get(key)
        if lbl is None:
            return
        lbl.config(text=text)
        job = self._flash_jobs.pop(key, None)
        if job:
            self.root.after_cancel(job)
        self._flash_jobs[key] = self.root.after(2500, lambda: lbl.config(text=""))

    def layout(self, W, H):
        cv, pn = self.canvas, panel_boxes(W, H)
        tx0, ty0, tx1, ty1 = pn["tally"]
        cv.coords(self._btn_win, tx0 + 12, ty1 - 12 - 36)  # nút Bật/Tắt nằm đáy thanh bên
        cv.coords(self._sep, 0, 0, 0, 0)
        cv.coords(self._dot, tx0 + 14, ty0 + 16, tx0 + 24, ty0 + 26)
        cv.coords(self._status_txt, tx0 + 32, ty0 + 11)
        cv.itemconfigure(self._status_txt, width=tx1 - tx0 - 44)
        cv.itemconfigure(self._btn_win, width=tx1 - tx0 - 24)
        x0, y0, x1, y1 = pn["card"]
        cv.coords(self._card_win, x0 + CARD_PAD, y0 + CARD_PAD)
        cv.itemconfigure(self._card_win, width=max(300, x1 - x0 - 2 * CARD_PAD), height=max(300, y1 - y0 - 2 * CARD_PAD))

    def on_resize(self, e):
        self.layout(e.width, e.height)
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(160, self.render_bg)  # chỉ vẽ lại nền khi ngừng kéo

    # ------------------------------------------------------------ ảnh nền
    def _load_bg(self):
        self._bg_src, self._cover_key, self._blur_key = None, None, None
        name = self.cfg.get("bg_image") or ""
        if not name:
            return
        p = Path(name)
        if not p.is_absolute():
            p = BASE_DIR / p
        try:
            with Image.open(p) as im:
                self._bg_src = im.convert("RGB")
        except Exception:
            self.logq.put((time.strftime("%H:%M:%S"), "Lỗi: không mở được ảnh nền, đang dùng nền mặc định"))

    def render_bg(self):
        self._resize_job = None
        W, H = self.canvas.winfo_width(), self.canvas.winfo_height()
        if W < 100 or H < 100:
            return
        if self._cover_key != (W, H):
            self._cover = cover_resize(self._bg_src or gradient_image(W, H), W, H, fast=True)
            self._cover_key = (W, H)
            self._blur_key = None
        img = self._cover
        blur = int(self.cfg.get("bg_blur", 0))
        if blur:
            # làm mờ trên bản nhỏ bằng nửa rồi phóng lại: nhanh gấp ~4 lần, mắt thường không phân biệt được
            if self._blur_key != (W, H, blur):
                small = img.resize((max(1, W // 2), max(1, H // 2)), Image.BILINEAR)
                small = small.filter(ImageFilter.GaussianBlur(blur / 2))
                self._blurred = small.resize((W, H), Image.BILINEAR)
                self._blur_key = (W, H, blur)
            img = self._blurred
        dim = int(self.cfg.get("bg_dim", 0)) / 100
        if dim:
            img = Image.blend(img, Image.new("RGB", img.size, "#000000"), dim)
        img = img.copy()  # không sửa vào bản cache
        # Thanh bên + dải tiêu đề: lớp kính mờ; khung nội dung và khối trạng thái: mặt phẳng đặc. Tất cả bo góc.
        pn = panel_boxes(W, H)
        glass_panel(img, pn["side"], RADIUS, GLASS, GLASS_ALPHA)
        glass_panel(img, pn["head"], RADIUS, GLASS, GLASS_ALPHA)
        solid_panel(img, pn["card"], RADIUS, P["card"], P["line"])
        solid_panel(img, pn["tally"], 14, TALLY, "#ffffff", 0.07)
        self._bg_photo = ImageTk.PhotoImage(img)
        self.canvas.itemconfigure(self._bg_item, image=self._bg_photo)

    def refresh_bg_ui(self):
        src, custom = self._bg_src, bool(self.cfg.get("bg_image"))
        if src is not None:
            text = f"Đang dùng ảnh của bạn ({src.width}×{src.height})."
        elif custom:
            text = "Không mở được ảnh đã chọn, đang dùng nền mặc định."
        else:
            text = "Đang dùng nền mặc định."
        self.lbl_bg.config(text=text)
        self._bg_thumb = ImageTk.PhotoImage(art_tile(src or gradient_image(224, 126), 224, 126, 12, P["card"]))
        self.bg_preview.config(image=self._bg_thumb)
        self.btn_bg_reset.state(["!disabled"] if custom else ["disabled"])

    def pick_bg(self):
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Chọn ảnh nền",
            filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.bmp *.webp *.gif"), ("Tất cả tệp", "*.*")],
        )
        if not path:
            return
        try:
            with Image.open(path) as im:
                img = im.convert("RGB")
            img.thumbnail((2560, 1600), RESAMPLE)  # đủ nét cho màn hình lớn, nhẹ bộ nhớ
            img.save(BASE_DIR / BG_FILE, "JPEG", quality=92)
        except Exception as e:
            messagebox.showerror("Không dùng được ảnh", f"Không mở hoặc lưu được ảnh này:\n{e}", parent=self.root)
            return
        self.cfg["bg_image"] = BG_FILE
        self.commit()
        self._load_bg()
        self.render_bg()
        self.refresh_bg_ui()

    def reset_bg(self):
        self.cfg["bg_image"] = ""
        self.commit()
        try:
            (BASE_DIR / BG_FILE).unlink()
        except OSError:
            pass
        self._load_bg()
        self.render_bg()
        self.refresh_bg_ui()

    def on_bg_slider(self, _=None):
        dim, blur = int(round(self.v_dim.get())), int(round(self.v_blur.get()))
        self.lbl_dim.config(text=f"{dim}%")
        self.lbl_blur.config(text=str(blur))
        if dim == self.cfg["bg_dim"] and blur == self.cfg["bg_blur"]:
            return
        self.cfg["bg_dim"], self.cfg["bg_blur"] = dim, blur
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(60, self.render_bg)
        if self._save_job:
            self.root.after_cancel(self._save_job)
        self._save_job = self.root.after(600, self._save_later)

    def _save_later(self):
        self._save_job = None
        self.commit()

    def on_theme(self):
        name = self.v_theme.get()
        if name == self.cfg["theme"]:
            return
        self.cfg["theme"] = name
        apply_style(self.root, name)
        retheme()
        self.update_nav()
        self.render_bg()
        self.refresh_bg_ui()
        self.commit()

    # ------------------------------------------------------------ điều hướng
    def nav_at(self, x, y):
        for key, n in self.nav.items():
            x0, y0, x1, y1 = n["box"]
            if x0 <= x <= x1 and y0 <= y <= y1:
                return key
        return None

    def on_motion(self, e):
        key = self.nav_at(e.x, e.y)
        if key != self._hover:
            self.nav_hover(key)

    def on_click(self, e):
        key = self.nav_at(e.x, e.y)
        if key:
            self.show_page(key)

    def nav_hover(self, key):
        self._hover = key
        self.update_nav()

    def update_nav(self):
        cv = self.canvas
        unseen = self.cfg.get("seen_version") != APP_VERSION
        for key, n in self.nav.items():
            active, hover = key == self.cur, key == self._hover
            cv.itemconfigure(n["bg"], state="normal" if (active or hover) else "hidden",
                             image=self._pill_act if active else self._pill_hov)
            cv.itemconfigure(n["bar"], state="normal" if active else "hidden")
            cv.itemconfigure(n["txt"], fill=SIDE_TEXT if (active or hover) else SIDE_MUTED,
                             font=(UI_SEMI if active else UI_FONT, 10))
            badge = "normal" if (key == "changelog" and unseen and not active) else "hidden"
            cv.itemconfigure(n["badge"], state=badge)
            cv.itemconfigure(n["badge_bg"], state=badge)
        cv.configure(cursor="hand2" if self._hover else "")

    def show_page(self, key):
        self.cur = key
        for k, pg in self.pages.items():
            if k == key:
                pg.grid()
            else:
                pg.grid_remove()
        _k, label, sub, _g = next(p for p in PAGES if p[0] == key)
        self.canvas.itemconfigure(self._title, text=label)
        self.canvas.itemconfigure(self._sub, text=sub)
        if key == "changelog" and self.cfg.get("seen_version") != APP_VERSION:
            self.cfg["seen_version"] = APP_VERSION
            self.commit()
        self.update_nav()

    def on_wheel(self, e):
        try:
            w = self.root.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return
        while w is not None:
            if isinstance(w, ScrollFrame):
                w.scroll(-3 if e.delta > 0 else 3)
                return
            w = getattr(w, "master", None)

    # ------------------------------------------------------------ khay hệ thống
    def start_tray(self):
        def call(fn):
            return lambda icon, item: self.root.after(0, fn)

        menu = pystray.Menu(
            pystray.MenuItem("Mở cửa sổ", call(self.show), default=True),
            pystray.MenuItem("Chế độ thu nhỏ", call(self.open_mini)),
            pystray.MenuItem(
                lambda item: "Thoát trạng thái rảnh" if FORCE_IDLE[0] else "Chuyển sang rảnh",
                call(self.toggle_idle),
            ),
            pystray.MenuItem(
                lambda item: "Tắt bot Nino" if self.bot.running else "Bật bot Nino",
                call(self.toggle_bot),
            ),
            pystray.MenuItem(
                lambda item: "Tắt Presence" if self.engine.running else "Bật Presence",
                call(self.toggle_engine),
            ),
            pystray.MenuItem("Thoát", call(self.quit)),
        )
        self.tray = pystray.Icon(APP_NAME, make_icon(), "Discord Presence", menu)
        self.tray.run_detached()

    def show(self):
        self.close_mini()
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    # ------------------------------------------------------------ chế độ thu nhỏ & thông báo nổi
    def open_mini(self):
        if self.mini is not None:
            return
        self.mini = MiniWindow(
            self.root, self.cfg.get("mini_pos", ""), self.toggle_idle,
            lambda: self.root.after(0, self.show), self.save_mini_pos,
        )
        self.root.withdraw()
        self.update_mini()

    def toggle_idle(self):
        """Nút ở cửa sổ thu nhỏ: ép hiện trạng thái rảnh / quay lại hiển thị bình thường (áp dụng ở lần cập nhật kế tiếp)."""
        FORCE_IDLE[0] = not FORCE_IDLE[0]
        self.v_force.set(FORCE_IDLE[0])
        self.update_mini()

    # ------------------------------------------------------------ Trạng thái rảnh (mặc định + tuỳ chỉnh)
    def build_idle(self):
        body = self.scroll_page("idle", self.save_idle, "Lưu trạng thái rảnh")
        self.s_show_idle, self.ci_on, self.ci_timer, self.v_force = (tk.BooleanVar() for _ in range(4))
        self.s_idle_txt, self.ci_cid, self.ci_type = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.ci_d, self.ci_s, self.ci_img, self.ci_lt = (tk.StringVar() for _ in range(4))
        self.ci_lu, self.ci_name, self.ci_start, self.ci_end = (tk.StringVar() for _ in range(4))
        self.ci_pause = tk.BooleanVar()

        # thẻ xem trước: đổi theo những gì đang nhập (chưa cần bấm Lưu)
        prev = ttk.Frame(body, style="Surface.TFrame", padding=18)
        prev.pack(fill="x", pady=(0, 26))
        ttk.Label(prev, text="Xem trước (chưa lưu)", style="FieldMuted.TLabel").pack(anchor="w")
        self.ip_type = ttk.Label(prev, text="", style="FieldIdle.TLabel")
        self.ip_type.pack(anchor="w", pady=(8, 0))
        self.ip_details = ttk.Label(prev, text="", style="FieldTitle.TLabel", wraplength=480, justify="left")
        self.ip_details.pack(anchor="w", pady=(4, 0))
        self.ip_state = ttk.Label(prev, text="", style="Field.TLabel", wraplength=480, justify="left")
        self.ip_state.pack(anchor="w")
        self.ip_app = ttk.Label(prev, text="", style="FieldMuted.TLabel", wraplength=480, justify="left")
        self.ip_app.pack(anchor="w", pady=(8, 0))
        self.ip_live = ttk.Label(prev, text="", style="FieldMuted.TLabel", wraplength=480, justify="left")
        self.ip_live.pack(anchor="w")

        sec = make_section(
            body, "Công tắc nhanh",
            "Dùng chung với nút ở cửa sổ thu nhỏ và menu khay. Bật thì app bỏ qua nhạc / web và chỉ hiện trạng thái rảnh "
            "(áp dụng ở lần cập nhật kế tiếp).",
        )
        ttk.Checkbutton(sec, text="Chuyển sang rảnh ngay", variable=self.v_force, command=self.on_force).pack(anchor="w", pady=2)
        self.add_check(sec, "Hiện trạng thái rảnh khi không mở web / media", self.s_show_idle)

        sec = make_section(body, "Rảnh mặc định", "Dùng Client ID chính ở tab Cài đặt. Áp dụng khi rảnh tuỳ chỉnh đang tắt.")
        g = ttk.Frame(sec)
        g.pack(anchor="w")
        self.add_entry(g, 0, "Dòng chữ khi rảnh", self.s_idle_txt, 36)

        sec = make_section(
            body, "Rảnh tuỳ chỉnh (Client ID khác)",
            "Dùng Application ID của một bot / app Discord khác (lấy ở Developer Portal): tên app đó sẽ hiện trên thẻ, vd "
            "“Đang nghe <tên app>”. Ảnh lớn phải là tên ảnh đã tải lên mục Rich Presence → Art Assets của app đó "
            "(hoặc một link ảnh). Khi rảnh, app tự đổi sang ID này; hết rảnh thì quay lại Client ID chính.",
        )
        self.add_check(sec, "Bật rảnh tuỳ chỉnh", self.ci_on)
        g = ttk.Frame(sec)
        g.pack(anchor="w", pady=(6, 0))
        self.add_entry(g, 0, "Client ID (Application ID)", self.ci_cid, 34)
        ttk.Label(g, text="Kiểu hiển thị").grid(row=1, column=0, sticky="w", pady=5, padx=(0, 16))
        ttk.Combobox(g, textvariable=self.ci_type, values=list(TYPE_LABEL.values()), state="readonly", width=14).grid(
            row=1, column=1, sticky="w", pady=5)
        self.add_entry(g, 2, "Dòng 1", self.ci_d, 40)
        self.add_entry(g, 3, "Dòng 2 (trống = ẩn)", self.ci_s, 40)
        self.add_entry(g, 4, "Ảnh lớn (tên ảnh hoặc link)", self.ci_img, 34)
        self.add_entry(g, 5, "Chữ khi rê vào ảnh", self.ci_lt, 34)
        self.add_entry(g, 6, "Link khi bấm vào ảnh", self.ci_lu, 34)
        self.add_entry(g, 7, "Tên hiển thị (vd: Spotify)", self.ci_name, 34)
        self.add_check(sec, "Hiện đồng hồ đếm thời gian đã rảnh", self.ci_timer)

        sec = make_section(
            body, "Thanh thời gian của rảnh tuỳ chỉnh",
            "Nhập dạng dd/mm/yyyy hh:mm:ss (hoặc timestamp giây). Kiểu Đang nghe / Đang xem sẽ hiện thanh timeline từ Bắt đầu đến "
            "Kết thúc; kiểu Đang chơi chỉ hiện thời gian đã trôi. Để trống cả hai thì dùng đồng hồ đếm ở trên. "
            "“Dừng thời gian khi offline”: lúc tắt app / mất kết nối Discord thanh thời gian đứng yên, online lại thì chạy tiếp.",
        )
        g = ttk.Frame(sec)
        g.pack(anchor="w", pady=(6, 0))
        self.add_entry(g, 0, "Bắt đầu", self.ci_start, 24)
        self.add_entry(g, 1, "Kết thúc", self.ci_end, 24)
        self.add_check(sec, "Dừng thời gian khi offline, lần online sau chạy tiếp", self.ci_pause)

        sec = make_section(
            body, "Nút bấm của rảnh tuỳ chỉnh",
            "Để trống cả hai thì dùng nút chung (Favicon & nút). Tối đa 2 nút.",
        )
        gb = ttk.Frame(sec)
        gb.pack(anchor="w")
        self.ci_btns = button_rows(gb, [], 0, 14, 34)

        for v in (self.ci_on, self.ci_cid, self.ci_type, self.ci_d, self.ci_s, self.s_idle_txt):
            v.trace_add("write", lambda *_: self.update_idle_preview())
        self.update_idle_preview()

    def update_idle_preview(self):
        try:
            cid = self.ci_cid.get().strip()
            if self.ci_on.get() and cid.isdigit():
                kind = LABEL_TYPE.get(self.ci_type.get(), "listening")
                self.ip_type.config(text=TYPE_LABEL[kind] + " · rảnh tuỳ chỉnh")
                self.ip_details.config(text=self.ci_d.get().strip() or "(chưa nhập dòng 1)")
                self.ip_state.config(text=self.ci_s.get().strip())
                self.ip_app.config(text=f"Hiện bằng Client ID {cid}")
            else:
                self.ip_type.config(text="Đang nghe · rảnh mặc định")
                self.ip_details.config(text=self.s_idle_txt.get().strip() or "Đang rảnh")
                self.ip_state.config(text=">.<")
                note = " (Client ID tuỳ chỉnh chưa hợp lệ nên chưa dùng)" if self.ci_on.get() else ""
                self.ip_app.config(text="Hiện bằng Client ID chính" + note)
        except (AttributeError, tk.TclError):
            pass

    def save_idle(self):
        cid, on = self.ci_cid.get().strip(), self.ci_on.get()
        if cid and not cid.isdigit():
            messagebox.showwarning("Sai Client ID", "Client ID chỉ gồm chữ số.", parent=self.root)
            return
        if on and not cid:
            messagebox.showwarning("Rảnh tuỳ chỉnh", "Hãy nhập Client ID của bot / app khác (hoặc tắt rảnh tuỳ chỉnh).", parent=self.root)
            return
        if on and not self.ci_d.get().strip():
            messagebox.showwarning("Rảnh tuỳ chỉnh", "Dòng 1 không được để trống.", parent=self.root)
            return
        btns = read_button_vars(self.ci_btns)
        if not check_buttons(btns, self.root):
            return
        st, en, lu = self.ci_start.get().strip(), self.ci_end.get().strip(), self.ci_lu.get().strip()
        t0, t1 = parse_ts(st), parse_ts(en)
        if (st and t0 is None) or (en and t1 is None):
            messagebox.showwarning("Rảnh tuỳ chỉnh", "Bắt đầu / Kết thúc phải có dạng dd/mm/yyyy hh:mm:ss (vd 18/11/2026 11:00:00).", parent=self.root)
            return
        if t0 and t1 and t1 <= t0:
            messagebox.showwarning("Rảnh tuỳ chỉnh", "Kết thúc phải sau Bắt đầu.", parent=self.root)
            return
        if lu and not lu.lower().startswith(("http://", "https://")):
            messagebox.showwarning("Rảnh tuỳ chỉnh", "Link khi bấm vào ảnh phải bắt đầu bằng http:// hoặc https://", parent=self.root)
            return
        self.cfg.update(
            show_idle=self.s_show_idle.get(),
            idle_details=self.s_idle_txt.get().strip() or "Đang rảnh",
            idle_custom_enabled=on,
            idle_custom_client_id=cid,
            idle_custom_type=LABEL_TYPE.get(self.ci_type.get(), "listening"),
            idle_custom_details=self.ci_d.get().strip(),
            idle_custom_state=self.ci_s.get().strip(),
            idle_custom_large_image=self.ci_img.get().strip(),
            idle_custom_large_text=self.ci_lt.get().strip(),
            idle_custom_timer=self.ci_timer.get(),
            idle_custom_start=st,
            idle_custom_end=en,
            idle_custom_pause=self.ci_pause.get(),
            idle_custom_large_url=lu,
            idle_custom_name=self.ci_name.get().strip(),
            idle_custom_buttons=btns,
        )
        self.commit()
        self.flash("idle", "Đã lưu")

    def on_force(self):
        FORCE_IDLE[0] = self.v_force.get()
        self.update_mini()

    # ------------------------------------------------------------ Bot Nino
    def toggle_bot(self):
        if self.bot.running:
            self.stop_bot()
        else:
            self.bot.start()

    def stop_bot(self):
        threading.Thread(target=self.bot.stop, daemon=True).start()  # chờ tiến trình tắt ở luồng nền, không đơ giao diện

    def build_bot(self):
        body = self.scroll_page("bot")
        self.v_botauto = tk.BooleanVar()

        card = ttk.Frame(body, style="Surface.TFrame", padding=18)
        card.pack(fill="x", pady=(0, 26))
        top = ttk.Frame(card, style="Field.TFrame")
        top.pack(fill="x")
        self.bot_dot = ttk.Label(top, text="●", style="Field.TLabel", foreground=DOT_OFF)
        self.bot_dot.pack(side="left")
        self.bot_state = ttk.Label(top, text="Đã dừng", style="FieldTitle.TLabel")
        self.bot_state.pack(side="left", padx=(8, 0))
        ttk.Label(card, text=f"Thư mục bot: {BOT_DIR}", style="FieldMuted.TLabel", wraplength=480, justify="left").pack(
            anchor="w", pady=(6, 0))
        bar = ttk.Frame(card, style="Field.TFrame")
        bar.pack(anchor="w", pady=(12, 0))
        self.btn_bot_on = ttk.Button(bar, text="Bật bot", style="Accent.TButton", command=self.bot.start)
        self.btn_bot_on.pack(side="left")
        self.btn_bot_off = ttk.Button(bar, text="Tắt bot", style="OnField.TButton", command=self.stop_bot)
        self.btn_bot_off.pack(side="left", padx=8)
        self.btn_bot_re = ttk.Button(bar, text="Khởi động lại", style="OnField.TButton", command=self.bot.restart)
        self.btn_bot_re.pack(side="left")
        ttk.Button(bar, text="Mở dashboard", style="Accent.TButton", command=self.open_bot_dashboard).pack(side="left", padx=8)

        sec = make_section(body, "Tuỳ chọn")
        row = ttk.Frame(sec)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="Tự bật bot khi mở app", variable=self.v_botauto, command=self.bot_opts_changed).pack(anchor="w", pady=2)
        tools = ttk.Frame(sec)
        tools.pack(anchor="w", pady=(8, 0))
        ttk.Button(tools, text="Mở thư mục bot", command=self.open_bot_dir).pack(side="left")
        ttk.Button(tools, text="Xem log bot", command=lambda: self.show_page("botlog")).pack(side="left", padx=8)

        self.lbl_botmsg = ttk.Label(body, text="", style="Ok.TLabel", wraplength=HINT_W, justify="left")
        self.lbl_botmsg.pack(anchor="w", pady=(4, 0))

    def bot_opts_changed(self):
        self.cfg["bot_auto_start"] = self.v_botauto.get()
        self.commit()

    def open_bot_dashboard(self):
        if not self.bot.running:
            self.set_botmsg("Hãy bật bot trước rồi mới mở dashboard.", True)
            return
        webbrowser.open(f"http://127.0.0.1:{BOT_PORT}/")

    def open_bot_dir(self):
        if BOT_DIR.exists():
            os.startfile(BOT_DIR)
        else:
            messagebox.showwarning("Bot Nino", f"Không thấy thư mục bot:\n{BOT_DIR}", parent=self.root)

    def set_botmsg(self, text, bad=False):
        self.lbl_botmsg.config(text=bot_clean(text), style="Bad.TLabel" if bad else "Ok.TLabel")

    # ------------------------------------------------------------ Log bot
    def build_botlog(self):
        f = self.page("botlog")
        bar = ttk.Frame(f)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bar, text="Xoá", command=self.clear_botlog).pack(side="right")
        ttk.Button(bar, text="Sao chép", command=self.copy_botlog).pack(side="right", padx=(0, 6))
        lbl = ttk.Label(bar, text="", style="Ok.TLabel")
        lbl.pack(side="left")
        self._flashers["botlog"] = lbl
        wrap = ttk.Frame(f, style="Surface.TFrame", padding=6)
        wrap.pack(fill="both", expand=True)
        self.btxt = tk.Text(wrap, wrap="word", state="disabled", relief="flat", bd=0, highlightthickness=0,
                            padx=12, pady=10, font=("Consolas", 9))
        sb = ttk.Scrollbar(wrap, command=self.btxt.yview, style="Field.Vertical.TScrollbar")
        self.btxt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.btxt.pack(side="left", fill="both", expand=True)

        def paint():
            self._paint_text(self.btxt)
            self.btxt.tag_configure("ts", foreground=P["muted"])
            self.btxt.tag_configure("err", foreground=P["bad"])

        themed(paint)

    def clear_botlog(self):
        self.btxt.configure(state="normal")
        self.btxt.delete("1.0", "end")
        self.btxt.configure(state="disabled")

    def copy_botlog(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.btxt.get("1.0", "end-1c"))
        self.flash("botlog", "Đã sao chép")

    def drain_botlog(self):
        items = []
        try:
            while True:
                items.append(self.botq.get_nowait())
        except queue.Empty:
            pass
        if not items:
            return
        t = self.btxt
        at_bottom = t.yview()[1] >= 0.999  # đang đọc log cũ (cuộn lên) thì không giật xuống đáy
        t.configure(state="normal")
        for ts, msg in items:
            t.insert("end", f"{ts}  ", "ts")
            t.insert("end", msg + "\n", "err" if BOT_ERR_RE.search(msg) else ())
        extra = int(t.index("end-1c").split(".")[0]) - 1 - LOG_MAX
        if extra > 0:
            t.delete("1.0", f"{extra + 1}.0")
        if at_bottom:
            t.see("end")
        t.configure(state="disabled")

    def update_extras(self, running, cur):
        """Mỗi giây: đồng bộ công tắc rảnh, dòng trạng thái ở tab Rảnh và khung điều khiển bot."""
        try:
            if self.v_force.get() != FORCE_IDLE[0]:
                self.v_force.set(FORCE_IDLE[0])  # bấm ở cửa sổ thu nhỏ / khay -> tab Trạng thái rảnh theo
            if not running:
                live = "Presence đang tắt"
            elif cur and cur.get("_idle"):
                live = "Đang hiển thị trên Discord: " + ("rảnh tuỳ chỉnh (Client ID khác)" if cur.get("_cid") else "rảnh mặc định")
            elif cur:
                live = "Đang hiển thị trên Discord: nguồn khác, chưa phải trạng thái rảnh"
            else:
                live = "Chưa có gì đang hiển thị trên Discord"
            self.ip_live.config(text=live)

            b = self.bot
            run, starting = b.running, b.busy
            self.bot_dot.config(foreground=DOT_ON if run else (DOT_WARN if starting else DOT_OFF))
            self.bot_state.config(text=b.state + (f" · đã chạy {fmt_dur(time.time() - b.started_at)}" if run else ""))
            self.btn_bot_on.config(state="disabled" if (run or starting) else "normal")
            self.btn_bot_off.config(state="normal" if run else "disabled")
            self.btn_bot_re.config(state="disabled" if starting else "normal")
        except Exception:
            pass

    def close_mini(self):
        if self.mini is not None:
            try:
                self.mini.destroy()
            except tk.TclError:
                pass
            self.mini = None

    def save_mini_pos(self, pos):
        self.cfg["mini_pos"] = pos
        self.commit()

    def update_mini(self):
        if self.mini is None:
            return
        try:
            running, status = self.engine.running, self.engine.status
            color = DOT_OFF
            if running:
                color = DOT_ON if "Đã kết nối" in status else DOT_WARN
            self.mini.update_state(
                running, color, self.pv_type.cget("text"), self.pv_details.cget("text"), self.pv_state.cget("text"),
                FORCE_IDLE[0],
            )
        except tk.TclError:
            self.mini = None

    def check_toast(self, running, cur):
        """Nguồn hiển thị đổi (vd: YouTube -> Facebook) thì hiện dòng chữ nhỏ nổi trên màn hình."""
        try:
            if not running:
                self._toast_key = None  # tắt Presence -> lần bật sau không báo
                return
            key = (cur or {}).get("_src")
            if not key:
                return
            prev, self._toast_key = self._toast_key, key
            if prev and prev != key and self.cfg.get("toast_enabled", True) and time.time() - self._toast_at > 2:
                self._toast_at = time.time()
                short = lambda s: s if len(s) <= 28 else s[:27] + "…"  # noqa: E731
                Toast.show(self.root, f"{short(prev)}  →  {short(key)}")
        except Exception:
            pass

    def save_size(self):
        try:
            if self.root.state() == "normal":
                self.cfg["window_size"] = f"{self.root.winfo_width()}x{self.root.winfo_height()}"
                self.commit()
        except tk.TclError:
            pass

    def on_close(self):
        self.save_size()
        if self.cfg["minimize_to_tray"]:
            self.root.withdraw()
        else:
            self.quit()

    def quit(self):
        self.save_size()
        self.engine.stop()
        self.bot.stop()
        try:
            self.tray.stop()
        except Exception:
            pass
        self.root.destroy()

    # ------------------------------------------------------------ config
    def commit(self):
        """Lưu config. Gán lại dict mới để luồng nền thấy thay đổi ngay."""
        self.cfg = dict(self.cfg)
        save_config({k: v for k, v in self.cfg.items() if not k.startswith("_")})

    def sync_from_cfg(self):
        """Đổ toàn bộ cấu hình hiện tại vào các ô nhập (dùng lúc mở app và sau khi nhập cấu hình)."""
        c = self.cfg
        self.v_media.set(c["show_media"])
        self.v_browse.set(c["show_browsing"])
        self.v_toast.set(c.get("toast_enabled", True))
        self.v_webtype.set(TYPE_LABEL.get(c.get("web_default_type"), TYPE_LABEL["playing"]))
        self.s_cid.set(c["client_id"])
        self.s_int.set(str(c["interval_seconds"]))
        self.s_img.set(c["large_image"])
        self.s_idle.set(str(c.get("idle_minutes", 0)))
        self.s_bstate.set(c["browsing_state"])
        self.s_hover.set(c["show_large_text"])
        self.s_focus.set(c["browsing_requires_focus"])
        self.s_auto.set(c["auto_start_presence"])
        self.s_tray.set(c["minimize_to_tray"])
        self.s_win.set(c["start_with_windows"])
        self.s_show_idle.set(c.get("show_idle", True))
        self.s_idle_txt.set(c.get("idle_details", "Đang rảnh"))
        self.s_quiet.set(c.get("quiet_enabled", False))
        self.s_qfrom.set(c.get("quiet_from", "23:00"))
        self.s_qto.set(c.get("quiet_to", "07:00"))
        self.v_fmode.set(c.get("favicon_mode", "small"))
        self.v_ftpl.set(c.get("favicon_url_template", DEFAULT_FAVICON_TPL))
        self.v_addr.set(c.get("read_address_bar", True))
        self.v_btn_on.set(c.get("buttons_enabled", True))
        for (lv, uv), b in zip(self.gb_vars, norm_buttons(c.get("buttons"))):
            lv.set(b["label"])
            uv.set(b["url"])
        self.ci_on.set(c.get("idle_custom_enabled", False))
        self.ci_cid.set(c.get("idle_custom_client_id", ""))
        self.ci_type.set(TYPE_LABEL.get(c.get("idle_custom_type"), TYPE_LABEL["listening"]))
        self.ci_d.set(c.get("idle_custom_details", ""))
        self.ci_s.set(c.get("idle_custom_state", ""))
        self.ci_img.set(c.get("idle_custom_large_image", ""))
        self.ci_lt.set(c.get("idle_custom_large_text", ""))
        self.ci_timer.set(c.get("idle_custom_timer", False))
        self.ci_start.set(c.get("idle_custom_start", ""))
        self.ci_end.set(c.get("idle_custom_end", ""))
        self.ci_pause.set(c.get("idle_custom_pause", False))
        self.ci_lu.set(c.get("idle_custom_large_url", ""))
        self.ci_name.set(c.get("idle_custom_name", ""))
        for (lv, uv), b in zip(self.ci_btns, norm_buttons(c.get("idle_custom_buttons"))):
            lv.set(b["label"])
            uv.set(b["url"])
        self.v_botauto.set(c.get("bot_auto_start", False))
        self.v_theme.set(c["theme"])
        self.v_dim.set(c["bg_dim"])
        self.v_blur.set(c["bg_blur"])
        self.lbl_dim.config(text=f"{c['bg_dim']}%")
        self.lbl_blur.config(text=str(c["bg_blur"]))
        self.refresh_sites()
        self.refresh_keywords()
        self.refresh_bg_ui()

    # ------------------------------------------------------------ Tổng quan
    def build_home(self):
        f = self.scroll_page("home")  # cuộn được để thêm mục mà không tràn khung khi cửa sổ thấp
        # thẻ hoạt động: giống thẻ người khác thấy trên hồ sơ Discord của bạn
        hero = ttk.Frame(f, style="Hero.TFrame", padding=(20, 16))
        hero.pack(fill="x", pady=(0, 22))
        top = ttk.Frame(hero, style="Field.TFrame")
        top.pack(fill="x")
        self.pv_icon = ttk.Label(top, style="Field.TLabel")
        self.pv_icon.pack(side="left", anchor="n", padx=(0, 18))
        txt = ttk.Frame(top, style="Field.TFrame")
        txt.pack(side="left", fill="x", expand=True, anchor="n")
        self.pv_type = ttk.Label(txt, text="Chưa có gì", style="FieldAccent.TLabel")
        self.pv_type.pack(anchor="w")
        self.pv_details = ttk.Label(txt, text="", style="HeroTitle.TLabel", wraplength=440, justify="left")
        self.pv_details.pack(anchor="w", pady=(3, 0))
        self.pv_state = ttk.Label(txt, text="", style="HeroSub.TLabel", wraplength=440, justify="left")
        self.pv_state.pack(anchor="w", pady=(2, 0))
        # hàng đồng hồ: số đã trôi qua; có thời lượng (nhạc) thì thêm thanh tiến độ
        self.pv_clock = ttk.Frame(txt, style="Field.TFrame")
        self.pv_time = ttk.Label(self.pv_clock, text="", style="HeroTime.TLabel")
        self.pv_time.pack(side="left")
        self.pv_cap = ttk.Label(self.pv_clock, text="", style="FieldMuted.TLabel")
        self.pv_cap.pack(side="left", padx=(8, 0), pady=(8, 0))
        self.pv_bar = tk.Canvas(self.pv_clock, height=8, highlightthickness=0, bd=0)
        themed(lambda: self.pv_bar.configure(bg=P["field"]))
        self._clock_shown = self._bar_shown = False
        self.pv_btns = ttk.Frame(hero, style="Field.TFrame")
        self.pv_btns.pack(fill="x")

        cols = ttk.Frame(f)
        cols.pack(fill="x")
        left = ttk.Frame(cols)
        left.pack(side="left", fill="both", expand=True, anchor="n")
        right = ttk.Frame(cols)
        right.pack(side="left", fill="both", expand=True, anchor="n", padx=(28, 0))

        sec = make_section(left, "Nguồn hiển thị", "Chọn thứ được phép hiện lên Discord.", wrap=260)
        self.v_media = tk.BooleanVar()
        self.v_browse = tk.BooleanVar()
        ttk.Checkbutton(sec, text="Nhạc / video đang phát", variable=self.v_media, command=self.quick_changed).pack(anchor="w", pady=2)
        ttk.Checkbutton(sec, text="Trang web đang duyệt", variable=self.v_browse, command=self.quick_changed).pack(anchor="w", pady=2)

        sec = make_section(left, "Kiểu hiển thị web khác", "Áp dụng cho trang web không nằm trong tab Trang web. Trang đã khai báo vẫn dùng kiểu riêng của nó.", wrap=260)
        self.v_webtype = tk.StringVar()
        cb = ttk.Combobox(sec, textvariable=self.v_webtype, values=list(TYPE_LABEL.values()), state="readonly", width=16)
        cb.pack(anchor="w", pady=2)
        cb.bind("<<ComboboxSelected>>", lambda _e: (cb.selection_clear(), self.quick_changed()))

        sec = make_section(
            right, "Thông báo",
            "Dòng chữ nhỏ nổi trên màn hình mỗi khi nguồn hiển thị đổi (vd: YouTube → Facebook). Không phải thông báo của Windows.",
            wrap=290,
        )
        self.v_toast = tk.BooleanVar()
        row = ttk.Frame(sec)
        row.pack(anchor="w")
        ttk.Checkbutton(row, text="Hiện khi đổi trạng thái", variable=self.v_toast, command=self.quick_changed).pack(side="left")
        ttk.Button(row, text="Xem thử", command=lambda: Toast.show(self.root, "YouTube  →  Facebook")).pack(side="left", padx=(14, 0))

        self.lbl_stats = ttk.Label(f, style="Muted.TLabel")
        self.lbl_stats.pack(anchor="w", pady=(0, 8))
        tools = ttk.Frame(f)
        tools.pack(anchor="w")
        ttk.Button(tools, text="Mở thư mục app", command=lambda: os.startfile(BASE_DIR)).pack(side="left")
        ttk.Button(tools, text="Thu xuống khay", command=self.root.withdraw).pack(side="left", padx=8)
        ttk.Button(tools, text="Chế độ thu nhỏ", command=self.open_mini).pack(side="left")

    def update_hero(self, cur, running):
        """Phần hình ảnh của thẻ hoạt động: màu theo loại, ô ảnh giữ chỗ, đồng hồ và thanh tiến độ. Chỉ đọc dữ liệu có sẵn."""
        try:
            text = self.pv_type.cget("text")
            key = kind_key(text) if cur else None
            self.pv_type.config(foreground=kind_color(text))
            self.btn_toggle.config(style="Ghost.TButton" if running else "Tally.TButton")
            if self._icon_key is None:  # nguồn không có ảnh -> ô giữ chỗ theo loại
                tiles = self.__dict__.setdefault("_tiles", {})
                tk_key = (key, P["field"])
                if tk_key not in tiles:
                    tiles[tk_key] = ImageTk.PhotoImage(kind_tile(key))
                self.pv_icon.config(image=tiles[tk_key])
            start = (cur or {}).get("start")
            if cur and start:
                now, end = time.time(), cur.get("end")
                self.pv_time.config(text=fmt_clock(now - start))
                if end and end > start:
                    self.pv_cap.config(text="/ " + fmt_clock(end - start))
                    if not self._bar_shown:
                        self.pv_bar.pack(side="left", fill="x", expand=True, padx=(16, 0), pady=(10, 0))
                        self._bar_shown = True
                    w = max(10, self.pv_bar.winfo_width())
                    frac = min(1.0, max(0.0, (now - start) / (end - start)))
                    self.pv_bar.delete("all")
                    self.pv_bar.create_line(4, 4, w - 4, 4, width=6, capstyle="round", fill=P["line"])
                    if frac > 0.01:
                        self.pv_bar.create_line(4, 4, 4 + (w - 8) * frac, 4, width=6, capstyle="round", fill=P[key or "accent"])
                else:
                    self.pv_cap.config(text="đã trôi qua")
                    if self._bar_shown:
                        self.pv_bar.pack_forget()
                        self._bar_shown = False
                if not self._clock_shown:
                    self.pv_clock.pack(anchor="w", fill="x", pady=(6, 0))
                    self._clock_shown = True
            elif self._clock_shown:
                self.pv_clock.pack_forget()
                self._clock_shown = False
        except tk.TclError:
            pass

    def quick_changed(self):
        self.cfg["show_media"] = self.v_media.get()
        self.cfg["show_browsing"] = self.v_browse.get()
        self.cfg["toast_enabled"] = self.v_toast.get()
        self.cfg["web_default_type"] = LABEL_TYPE.get(self.v_webtype.get(), "playing")
        self.commit()

    def toggle_engine(self):
        if self.engine.running:
            self.engine.stop()
        else:
            self.engine.start()

    # ------------------------------------------------------------ Trang web
    def build_sites(self):
        f = self.page("sites")
        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(0, 10))
        for text, cmd, style in [
            ("Thêm", self.add_site, "Accent.TButton"),
            ("Sửa", self.edit_site, "TButton"),
            ("Bật / tắt", self.toggle_site, "TButton"),
            ("Xoá", self.delete_site, "TButton"),
        ]:
            ttk.Button(bar, text=text, style=style, command=cmd).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="Khôi phục", command=self.reset_sites).pack(side="right")
        ttk.Button(bar, text="▼", width=3, command=lambda: self.move_site(1)).pack(side="right", padx=(0, 6))
        ttk.Button(bar, text="▲", width=3, command=lambda: self.move_site(-1)).pack(side="right", padx=(0, 6))

        wrap = ttk.Frame(f, style="Surface.TFrame", padding=6)
        wrap.pack(fill="both", expand=True)
        cols = ("on", "name", "match", "type", "domain", "state")
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for c, t, w, stretch in [
            ("on", "Bật", 44, False),
            ("name", "Tên", 120, False),
            ("match", "Từ khoá", 120, False),
            ("type", "Kiểu", 84, False),
            ("domain", "Tên miền", 130, False),
            ("state", "Dòng 2", 100, True),
        ]:
            self.tree.heading(c, text=t, anchor="center" if c in ("on", "type") else "w")
            self.tree.column(c, width=w, stretch=stretch, anchor="center" if c in ("on", "type") else "w")
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.tree.yview, style="Field.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.edit_site())

    def refresh_sites(self, select=None):
        self.tree.delete(*self.tree.get_children())
        for i, s in enumerate(self.cfg["sites"]):
            self.tree.insert(
                "", "end", iid=str(i),
                values=("✔" if s["enabled"] else "—", s["name"], s["match"], TYPE_LABEL[s["type"]], s.get("domain", ""), s["state"]),
            )
        if select is not None and str(select) in self.tree.get_children():
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

    def selected(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def add_site(self):
        dlg = SiteDialog(self.root)
        if dlg.result:
            self.cfg["sites"].insert(0, dlg.result)  # ưu tiên cao nhất
            self.commit()
            self.refresh_sites(0)

    def edit_site(self):
        i = self.selected()
        if i is None:
            return
        dlg = SiteDialog(self.root, self.cfg["sites"][i])
        if dlg.result:
            self.cfg["sites"][i] = dlg.result
            self.commit()
            self.refresh_sites(i)

    def toggle_site(self):
        i = self.selected()
        if i is None:
            return
        s = self.cfg["sites"][i]
        s["enabled"] = not s["enabled"]
        self.commit()
        self.refresh_sites(i)

    def delete_site(self):
        i = self.selected()
        if i is None:
            return
        if messagebox.askyesno("Xoá", f"Xoá “{self.cfg['sites'][i]['name']}”?", parent=self.root):
            del self.cfg["sites"][i]
            self.commit()
            self.refresh_sites()

    def move_site(self, d):
        i = self.selected()
        if i is None:
            return
        j = i + d
        sites = self.cfg["sites"]
        if 0 <= j < len(sites):
            sites[i], sites[j] = sites[j], sites[i]
            self.commit()
            self.refresh_sites(j)

    def reset_sites(self):
        if messagebox.askyesno(
            "Khôi phục", "Đưa danh sách về mặc định? Các trang bạn tự thêm sẽ bị xoá.", parent=self.root
        ):
            self.cfg["sites"] = default_sites()
            self.commit()
            self.refresh_sites()

    # ------------------------------------------------------------ Favicon & nút
    def run_bg(self, fn, cb):
        """Chạy fn ở luồng nền (không đơ giao diện), xong thì gọi cb(kết_quả) ở luồng giao diện."""
        box = []

        def work():
            try:
                box.append(fn())
            except Exception:
                box.append(None)

        threading.Thread(target=work, daemon=True).start()

        def poll():
            if box:
                cb(box[0])
            else:
                self.root.after(150, poll)

        poll()

    def build_visual(self):
        body = self.scroll_page("visual", self.save_visual)

        fav = make_section(
            body, "Favicon tự động",
            "App lấy favicon của trang đang xem và gửi lên Discord làm ảnh. Tên miền được xác định theo thứ tự: "
            "ô Tên miền của trang → thanh địa chỉ trình duyệt → từ khoá / danh sách có sẵn.",
        )
        self.v_fmode = tk.StringVar()
        r = ttk.Frame(fav)
        r.pack(anchor="w")
        for text, val in [("Tắt", "off"), ("Biểu tượng nhỏ (góc ảnh lớn)", "small"), ("Dùng làm ảnh lớn", "large")]:
            ttk.Radiobutton(r, text=text, value=val, variable=self.v_fmode, style="Chip.TRadiobutton").pack(side="left", padx=(0, 8))
        row = ttk.Frame(fav)
        row.pack(fill="x", pady=8)
        ttk.Label(row, text="Nguồn favicon").pack(side="left")
        self.v_ftpl = tk.StringVar()
        ttk.Entry(row, textvariable=self.v_ftpl).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(row, text="Mặc định", command=lambda: self.v_ftpl.set(DEFAULT_FAVICON_TPL)).pack(side="left")
        self.v_addr = tk.BooleanVar()
        ttk.Checkbutton(fav, text="Tự đọc địa chỉ trang từ thanh địa chỉ trình duyệt (thử nghiệm)", variable=self.v_addr).pack(anchor="w")
        ok = auto is not None
        ttk.Label(
            fav,
            style="Ok.TLabel" if ok else "Bad.TLabel",
            text="Thư viện uiautomation: sẵn sàng" if ok else "Chưa có thư viện uiautomation → chỉ dùng tên miền khai báo / danh sách có sẵn",
        ).pack(anchor="w", pady=(2, 0))
        test = ttk.Frame(fav)
        test.pack(fill="x", pady=(10, 0))
        self.v_tdom = tk.StringVar(value="youtube.com")
        ttk.Entry(test, textvariable=self.v_tdom, width=22).pack(side="left")
        ttk.Button(test, text="Thử lấy favicon", command=self.test_favicon).pack(side="left", padx=6)
        ttk.Button(test, text="Thử đọc thanh địa chỉ", command=self.test_address).pack(side="left")
        res = ttk.Frame(fav)
        res.pack(fill="x", pady=(6, 0))
        self.lbl_test_icon = ttk.Label(res)
        self.lbl_test_icon.pack(side="left")
        self.lbl_test = ttk.Label(res, text="", style="Muted.TLabel", wraplength=HINT_W - 50, justify="left")
        self.lbl_test.pack(side="left", padx=6)

        bt = make_section(
            body, "Nút bấm dưới thẻ (tối đa 2)",
            "Nút chung áp dụng cho mọi trạng thái, trừ khi trang có nút riêng. Trong chữ nút dùng được {title} {artist} {site} {domain}. "
            "Trong link dùng được {url} (địa chỉ trang đang mở), {domain}, {title_q}, {artist_q} (đã mã hoá, để ghép vào link tìm kiếm). "
            "Nút nào có {url} mà app không đọc được địa chỉ thì tự ẩn.\n"
            "Lưu ý: Discord không hiện nút trên chính máy bạn, hãy nhìn từ tài khoản khác.",
        )
        self.v_btn_on = tk.BooleanVar()
        ttk.Checkbutton(bt, text="Hiện nút bấm", variable=self.v_btn_on).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 6))
        self.gb_vars = button_rows(bt, None, start_row=1)

    def test_favicon(self):
        d = clean_domain(self.v_tdom.get())
        if not d:
            return
        url = favicon_url(self.v_ftpl.get().strip(), d)
        self.lbl_test.config(text="Đang tải…")

        def done(img):
            if img is None:
                self.lbl_test_icon.config(image="")
                self.lbl_test.config(text="Không tải được favicon (kiểm tra mạng / nguồn favicon).")
                return
            self._test_photo = ImageTk.PhotoImage(img.resize((32, 32)))
            self.lbl_test_icon.config(image=self._test_photo)
            self.lbl_test.config(text="Tải được favicon")

        self.run_bg(lambda: ICONS.fetch(url), done)

    def test_address(self):
        self.lbl_test.config(text="Đang đọc…")
        self.lbl_test_icon.config(image="")

        def work():
            bt = top_browser_title()
            if not bt:
                return "Không thấy cửa sổ trình duyệt nào (hoặc đang là tab riêng tư)."
            if auto is None:
                return "Chưa có thư viện uiautomation."
            _url_cache.clear()
            url = read_address_bar(bt[2], bt[0])
            return f"Đọc được: {url}" if url else "Không đọc được địa chỉ từ cửa sổ này."

        self.run_bg(work, lambda t: self.lbl_test.config(text=t or "Có lỗi khi đọc."))

    def save_visual(self):
        btns = read_button_vars(self.gb_vars)
        if not check_buttons(btns, self.root):
            return
        tpl = self.v_ftpl.get().strip() or DEFAULT_FAVICON_TPL
        if "{domain}" not in tpl:
            messagebox.showwarning("Nguồn favicon", "Link nguồn favicon phải chứa {domain}.", parent=self.root)
            return
        self.cfg.update(
            favicon_mode=self.v_fmode.get(),
            favicon_url_template=tpl,
            read_address_bar=self.v_addr.get(),
            buttons_enabled=self.v_btn_on.get(),
            buttons=btns,
        )
        self.commit()
        self.flash("visual", "Đã lưu")

    # ------------------------------------------------------------ Chặn từ khoá
    def build_block(self):
        f = self.page("block")
        row = ttk.Frame(f)
        row.pack(fill="x", pady=(0, 10))
        self.v_kw = tk.StringVar()
        e = ttk.Entry(row, textvariable=self.v_kw)
        e.pack(side="left", fill="x", expand=True)
        e.bind("<Return>", lambda ev: self.add_kw())
        ttk.Button(row, text="Thêm", style="Accent.TButton", command=self.add_kw).pack(side="left", padx=6)
        ttk.Button(row, text="Xoá mục chọn", command=self.del_kw).pack(side="left")
        ttk.Label(f, text="Ví dụ: bank, mail, password. Không phân biệt hoa thường.", style="Muted.TLabel").pack(anchor="w", pady=(0, 8))
        wrap = ttk.Frame(f, style="Surface.TFrame", padding=8)
        wrap.pack(fill="both", expand=True)
        self.lb = tk.Listbox(wrap, relief="flat", bd=0, highlightthickness=0, activestyle="none", exportselection=False, font=(UI_FONT, 11))
        themed(lambda: self.lb.configure(
            bg=P["field"], fg=P["text"], selectbackground=P["sel"], selectforeground=P["text"],
            highlightbackground=P["line"], highlightcolor=P["line"]))
        sb = ttk.Scrollbar(wrap, orient="vertical", command=self.lb.yview, style="Field.Vertical.TScrollbar")
        self.lb.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.lb.pack(side="left", fill="both", expand=True)

    def refresh_keywords(self):
        self.lb.delete(0, "end")
        for k in self.cfg["blacklist_keywords"]:
            self.lb.insert("end", k)

    def add_kw(self):
        k = self.v_kw.get().strip()
        if k and k.lower() not in [x.lower() for x in self.cfg["blacklist_keywords"]]:
            self.cfg["blacklist_keywords"] = self.cfg["blacklist_keywords"] + [k]
            self.lb.insert("end", k)
            self.commit()
        self.v_kw.set("")

    def del_kw(self):
        sel = self.lb.curselection()
        if not sel:
            return
        kws = list(self.cfg["blacklist_keywords"])
        del kws[sel[0]]
        self.cfg["blacklist_keywords"] = kws
        self.lb.delete(sel[0])
        self.commit()

    # ------------------------------------------------------------ Giao diện
    def build_look(self):
        body = self.scroll_page("look")
        sec = make_section(
            body, "Ảnh nền",
            "Ảnh được cắt vừa khung cửa sổ và sao chép vào thư mục app, nên bạn có thể xoá file gốc. "
            "Thanh bên trái là lớp kính mờ nên chữ luôn dễ đọc, dù ảnh sáng hay rối.",
        )
        self.bg_preview = ttk.Label(sec)
        self.bg_preview.grid(row=0, column=0, rowspan=2, sticky="nw", padx=(0, 18))
        self.lbl_bg = ttk.Label(sec, wraplength=280, justify="left")
        self.lbl_bg.grid(row=0, column=1, sticky="sw")
        row = ttk.Frame(sec)
        row.grid(row=1, column=1, sticky="nw", pady=(8, 0))
        ttk.Button(row, text="Chọn ảnh…", style="Accent.TButton", command=self.pick_bg).pack(side="left")
        self.btn_bg_reset = ttk.Button(row, text="Dùng nền mặc định", command=self.reset_bg)
        self.btn_bg_reset.pack(side="left", padx=8)

        sec = make_section(body, "Độ dễ đọc", "Tăng độ tối hoặc làm mờ nếu ảnh nền quá chói hoặc quá rối.")
        self.v_dim, self.v_blur = tk.DoubleVar(), tk.DoubleVar()
        for r, (label, var, hi) in enumerate([("Độ tối", self.v_dim, 85), ("Làm mờ", self.v_blur, 20)]):
            ttk.Label(sec, text=label).grid(row=r, column=0, sticky="w", pady=6, padx=(0, 18))
            ttk.Scale(sec, from_=0, to=hi, variable=var, length=280, command=self.on_bg_slider).grid(row=r, column=1, sticky="w")
            lbl = ttk.Label(sec, width=5, style="Muted.TLabel")
            lbl.grid(row=r, column=2, sticky="w", padx=(12, 0))
            if r == 0:
                self.lbl_dim = lbl
            else:
                self.lbl_blur = lbl

        sec = make_section(body, "Chế độ màu", "Áp dụng cho khung nội dung bên phải. Thanh bên trái luôn tối.")
        self.v_theme = tk.StringVar()
        for text, val in [("Tối", "dark"), ("Sáng", "light")]:
            ttk.Radiobutton(sec, text=text, value=val, variable=self.v_theme, command=self.on_theme,
                            style="Chip.TRadiobutton").pack(side="left", padx=(0, 8))

    # ------------------------------------------------------------ Cài đặt
    def add_entry(self, parent, row, label, var, width):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 16))
        e = ttk.Entry(parent, textvariable=var, width=width)
        e.grid(row=row, column=1, sticky="w", pady=5)
        return e

    @staticmethod
    def add_check(parent, text, var):
        ttk.Checkbutton(parent, text=text, variable=var).pack(anchor="w", pady=2)

    def build_settings(self):
        body = self.scroll_page("settings", self.save_settings, "Lưu cài đặt")
        self.s_cid, self.s_int, self.s_img = tk.StringVar(), tk.StringVar(), tk.StringVar()
        self.s_idle, self.s_bstate = tk.StringVar(), tk.StringVar()
        self.s_qfrom, self.s_qto = tk.StringVar(), tk.StringVar()
        (self.s_hover, self.s_focus, self.s_auto, self.s_tray, self.s_win, self.s_quiet) = (
            tk.BooleanVar() for _ in range(6)
        )

        sec = make_section(body, "Kết nối")
        g = ttk.Frame(sec)
        g.pack(anchor="w")
        self.add_entry(g, 0, "Client ID (Application ID)", self.s_cid, 34)
        self.add_entry(g, 1, "Chu kỳ cập nhật (giây)", self.s_int, 8)

        sec = make_section(body, "Nội dung hiển thị")
        g = ttk.Frame(sec)
        g.pack(anchor="w", pady=(0, 6))
        self.add_entry(g, 0, "Tên ảnh lớn mặc định", self.s_img, 24)
        self.add_entry(g, 1, "Dòng 2 khi duyệt web (trống = ẩn)", self.s_bstate, 36)
        self.add_check(sec, "Hiện dòng chữ dưới cùng khi rê vào ảnh (tên nguồn, vd: Media, YouTube)", self.s_hover)
        self.add_check(sec, "Chỉ hiện web khi cửa sổ trình duyệt đang được focus", self.s_focus)

        sec = make_section(
            body, "Tự ẩn trạng thái",
            "Giờ yên lặng ẩn mọi trạng thái trong khung giờ bạn đặt, kể cả khung qua nửa đêm (vd: 23:00 đến 07:00).",
        )
        g = ttk.Frame(sec)
        g.pack(anchor="w", pady=(0, 6))
        self.add_entry(g, 0, "Ẩn web khi không thao tác (phút, 0 = tắt)", self.s_idle, 8)
        self.add_check(sec, "Bật giờ yên lặng", self.s_quiet)
        q = ttk.Frame(sec)
        q.pack(anchor="w", pady=(2, 0))
        ttk.Label(q, text="Từ").pack(side="left")
        ttk.Entry(q, textvariable=self.s_qfrom, width=7).pack(side="left", padx=8)
        ttk.Label(q, text="đến").pack(side="left")
        ttk.Entry(q, textvariable=self.s_qto, width=7).pack(side="left", padx=8)
        ttk.Label(q, text="(giờ:phút, vd 23:00)", style="Muted.TLabel").pack(side="left")

        sec = make_section(body, "Ứng dụng")
        self.add_check(sec, "Tự bật Presence khi mở app", self.s_auto)
        self.add_check(sec, "Bấm X thì thu xuống khay (không thoát hẳn)", self.s_tray)
        self.add_check(sec, "Khởi động cùng Windows (mở sẵn dưới khay)", self.s_win)

        sec = make_section(
            body, "Sao lưu cấu hình",
            "Xuất toàn bộ cài đặt (trang web, nút, từ khoá chặn…) ra file để sao lưu hoặc chuyển sang máy khác. "
            "Ảnh nền và kích thước cửa sổ không nằm trong file.",
        )
        ttk.Button(sec, text="Xuất cấu hình…", command=self.export_cfg).pack(side="left")
        ttk.Button(sec, text="Nhập cấu hình…", command=self.import_cfg).pack(side="left", padx=8)

    def save_settings(self):
        try:
            interval = float(self.s_int.get().replace(",", "."))
            if interval < 1:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Sai giá trị", "Chu kỳ cập nhật phải là số từ 1 trở lên.", parent=self.root)
            return
        try:
            idle = int(self.s_idle.get().strip() or "0")
            if idle < 0:
                raise ValueError
        except ValueError:
            messagebox.showwarning("Sai giá trị", "Số phút không thao tác phải là số nguyên từ 0 trở lên.", parent=self.root)
            return
        cid = self.s_cid.get().strip()
        if cid and not cid.isdigit():
            messagebox.showwarning("Sai Client ID", "Client ID chỉ gồm chữ số.", parent=self.root)
            return
        qf, qt = parse_hhmm(self.s_qfrom.get()), parse_hhmm(self.s_qto.get())
        if self.s_quiet.get() and (qf is None or qt is None or qf == qt):
            messagebox.showwarning(
                "Giờ yên lặng", "Hãy nhập giờ bắt đầu và kết thúc khác nhau, dạng giờ:phút (vd 23:00 và 07:00).", parent=self.root
            )
            return
        fmt = lambda m, old: f"{m // 60:02d}:{m % 60:02d}" if m is not None else old  # noqa: E731
        self.cfg.update(
            client_id=cid,
            interval_seconds=interval,
            idle_minutes=idle,
            large_image=self.s_img.get().strip() or "logo",
            browsing_state=self.s_bstate.get().strip(),
            show_large_text=self.s_hover.get(),
            browsing_requires_focus=self.s_focus.get(),
            auto_start_presence=self.s_auto.get(),
            minimize_to_tray=self.s_tray.get(),
            start_with_windows=self.s_win.get(),
            quiet_enabled=self.s_quiet.get(),
            quiet_from=fmt(qf, self.cfg["quiet_from"]),
            quiet_to=fmt(qt, self.cfg["quiet_to"]),
        )
        self.s_qfrom.set(self.cfg["quiet_from"])
        self.s_qto.set(self.cfg["quiet_to"])
        try:
            set_autostart(self.s_win.get())
        except Exception as e:
            messagebox.showwarning("Khởi động cùng Windows", f"Không đặt được: {e}", parent=self.root)
        self.commit()
        self.flash("settings", "Đã lưu")

    def export_cfg(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, title="Xuất cấu hình", defaultextension=".json",
            initialfile="discord-presence-config.json", filetypes=[("JSON", "*.json")],
        )
        if not path:
            return
        data = {k: v for k, v in self.cfg.items() if not k.startswith("_") and k not in LOCAL_KEYS}
        try:
            Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as e:
            messagebox.showerror("Xuất cấu hình", f"Không ghi được file:\n{e}", parent=self.root)
            return
        self.flash("settings", "Đã xuất cấu hình")

    def import_cfg(self):
        path = filedialog.askopenfilename(parent=self.root, title="Nhập cấu hình", filetypes=[("JSON", "*.json"), ("Tất cả tệp", "*.*")])
        if not path:
            return
        try:
            raw = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("File không phải là cấu hình của app này.")
        except Exception as e:
            messagebox.showerror("Nhập cấu hình", f"Không đọc được file:\n{e}", parent=self.root)
            return
        if not messagebox.askyesno(
            "Nhập cấu hình",
            "Thay toàn bộ cấu hình hiện tại bằng file này?\n(Ảnh nền và kích thước cửa sổ được giữ nguyên.)",
            parent=self.root,
        ):
            return
        cfg, _ = normalize_config(raw)
        for k in LOCAL_KEYS:
            cfg[k] = self.cfg.get(k, DEFAULT_CONFIG[k])
        theme_changed = cfg["theme"] != self.cfg["theme"]
        self.cfg = cfg
        self.commit()
        try:
            set_autostart(cfg["start_with_windows"])
        except Exception:
            pass
        self.sync_from_cfg()
        if theme_changed:
            apply_style(self.root, cfg["theme"])
            retheme()
            self.update_nav()
        self.render_bg()
        self.flash("settings", "Đã nhập cấu hình")

    # ------------------------------------------------------------ Hoạt động (log)
    def _paint_text(self, widget):
        widget.configure(
            bg=P["field"], fg=P["text"], insertbackground=P["text"], selectbackground=P["sel"],
            selectforeground=P["text"], highlightbackground=P["line"], highlightcolor=P["line"],
        )

    def build_log(self):
        f = self.page("log")
        bar = ttk.Frame(f)
        bar.pack(side="bottom", fill="x", pady=(10, 0))
        ttk.Button(bar, text="Xoá", command=self.clear_log).pack(side="right")
        ttk.Button(bar, text="Sao chép", command=self.copy_log).pack(side="right", padx=(0, 6))
        lbl = ttk.Label(bar, text="", style="Ok.TLabel")
        lbl.pack(side="left")
        self._flashers["log"] = lbl
        wrap = ttk.Frame(f, style="Surface.TFrame", padding=6)
        wrap.pack(fill="both", expand=True)
        self.txt = tk.Text(wrap, wrap="word", state="disabled", relief="flat", bd=0, highlightthickness=0,
                           padx=12, pady=10, font=("Consolas", 9))
        sb = ttk.Scrollbar(wrap, command=self.txt.yview, style="Field.Vertical.TScrollbar")
        self.txt.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.txt.pack(side="left", fill="both", expand=True)

        def paint():
            self._paint_text(self.txt)
            self.txt.tag_configure("ts", foreground=P["muted"])
            self.txt.tag_configure("err", foreground=P["bad"])

        themed(paint)

    def clear_log(self):
        self.txt.configure(state="normal")
        self.txt.delete("1.0", "end")
        self.txt.configure(state="disabled")

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.txt.get("1.0", "end-1c"))
        self.flash("log", "Đã sao chép")

    def drain_log(self):
        items = []
        try:
            while True:
                items.append(self.logq.get_nowait())
        except queue.Empty:
            pass
        if not items:
            return
        t = self.txt
        t.configure(state="normal")
        for ts, msg in items:
            t.insert("end", f"{ts}  ", "ts")
            t.insert("end", msg + "\n", "err" if msg.startswith("Lỗi") else ())
        extra = int(t.index("end-1c").split(".")[0]) - 1 - LOG_MAX
        if extra > 0:
            t.delete("1.0", f"{extra + 1}.0")
        t.see("end")
        t.configure(state="disabled")

    # ------------------------------------------------------------ Nhật ký update
    def build_changelog(self):
        f = self.page("changelog")
        wrap = ttk.Frame(f, style="Surface.TFrame", padding=6)
        wrap.pack(fill="both", expand=True)
        self.cl = tk.Text(wrap, wrap="word", state="disabled", relief="flat", bd=0, highlightthickness=0,
                          padx=16, pady=12, font=(UI_FONT, 10), cursor="arrow")
        sb = ttk.Scrollbar(wrap, command=self.cl.yview, style="Field.Vertical.TScrollbar")
        self.cl.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.cl.pack(side="left", fill="both", expand=True)

        def paint():
            t = self.cl
            self._paint_text(t)
            t.tag_configure("ver", font=(UI_SEMI, 14), foreground=P["text"], spacing1=8)
            t.tag_configure("cur", font=(UI_SEMI, 9), foreground=P["ok"])
            t.tag_configure("date", font=(UI_FONT, 9), foreground=P["muted"])
            t.tag_configure("title", font=(UI_SEMI, 10), foreground=P["accent"], spacing3=6)
            t.tag_configure("row", lmargin1=8, lmargin2=64, tabs=(64,), spacing1=2)
            t.tag_configure("k_add", font=(UI_SEMI, 9), foreground=P["ok"])
            t.tag_configure("k_fix", font=(UI_SEMI, 9), foreground=P["accent"])
            t.tag_configure("k_change", font=(UI_SEMI, 9), foreground=P["warn"])
            t.tag_configure("k_remove", font=(UI_SEMI, 9), foreground=P["bad"])

        themed(paint)
        t = self.cl
        t.configure(state="normal")
        for i, (ver, date, title, items) in enumerate(CHANGELOG):
            if i:
                t.insert("end", "\n")
            t.insert("end", f"Phiên bản {ver}", "ver")
            if ver == APP_VERSION:
                t.insert("end", "   đang dùng", "cur")
            if date:
                t.insert("end", f"   {date}", "date")
            t.insert("end", "\n" + title + "\n", "title")
            for kind, text in items:
                t.insert("end", KIND_LABEL[kind], ("row", f"k_{kind}"))
                t.insert("end", "\t" + text + "\n", "row")
        t.configure(state="disabled")

    # ------------------------------------------------------------ vòng cập nhật UI
    def show_card_extras(self, cur):
        """Hiện favicon + nút bấm trong thẻ xem trước ở tab Tổng quan."""
        img_url, btns = None, ()
        if cur:
            big = str(cur.get("large_image") or "")
            img_url = cur.get("small_image") or (big if big.startswith("http") else None)
            btns = tuple((b["label"], b["url"]) for b in (cur.get("buttons") or []))
        want = None
        if img_url:
            ICONS.request(img_url)
            if ICONS.imgs.get(img_url) is not None:
                want = img_url
        if want != self._icon_key:
            if want is None:
                self.pv_icon.config(image="")
            else:
                ph = self._photos.get(want) or ImageTk.PhotoImage(art_tile(ICONS.imgs[want], 76, 76, 16))
                self._photos[want] = ph
                self.pv_icon.config(image=ph)
            self._icon_key = want
        if btns != self._btn_key:
            for w in self.pv_btns.winfo_children():
                w.destroy()
            for label, url in btns:
                ttk.Button(self.pv_btns, text=label, style="OnField.TButton", command=lambda u=url: webbrowser.open(u)).pack(side="left", padx=(0, 8), pady=(12, 0))
            self._btn_key = btns

    def tick(self):
        self.drain_log()
        self.drain_botlog()
        running, status = self.engine.running, self.engine.status
        self.canvas.itemconfigure(self._status_txt, text=status)
        self.btn_toggle.config(text="Tắt Presence" if running else "Bật Presence")
        color = DOT_OFF
        if running:
            color = DOT_ON if "Đã kết nối" in status else DOT_WARN
        self.canvas.itemconfigure(self._dot, fill=color)

        cur = self.engine.current if running else None
        tip = "Discord Presence — " + ("đang bật" if running else "đã tắt")
        if cur:
            kind = ACT_KIND.get(cur.get("activity_type"), "playing")
            tag = (" · rảnh tuỳ chỉnh" if cur.get("_cid") else " · rảnh") if cur.get("_idle") else ""
            self.pv_type.config(text=TYPE_LABEL[kind] + tag)
            self.pv_details.config(text=cur.get("details") or "")
            self.pv_state.config(text=cur.get("state") or "")
            self.show_card_extras(cur)
            tip = f"Discord Presence — {TYPE_LABEL[kind]}: {cur.get('details') or ''}"
        else:
            self.show_card_extras(None)
            if not running:
                kind_text, details = "Đã tắt", "Presence đang tắt"
            elif in_quiet_hours(self.cfg):
                kind_text, details = "Giờ yên lặng", "Đang ẩn trạng thái theo giờ yên lặng"
            else:
                kind_text, details = "Chưa có gì", "Chưa có gì đang hiển thị trên Discord"
            self.pv_type.config(text=kind_text)
            self.pv_details.config(text=details)
            self.pv_state.config(text="")

        self.update_hero(cur, running)
        self.check_toast(running, cur)
        self.update_mini()
        self.update_extras(running, cur)

        if running:
            self.lbl_stats.config(text=f"Đã chạy {fmt_dur(time.time() - self.engine.started_at)} · {self.engine.updates} lần cập nhật trạng thái")
        else:
            self.lbl_stats.config(text="Presence đang tắt")

        tip = tip[:120]  # tooltip khay Windows giới hạn ~127 ký tự
        if self.tray is not None and tip != self._tray_tip:
            try:
                self.tray.title = tip
                self._tray_tip = tip
            except Exception:
                pass
        self.root.after(1000, self.tick)


def single_instance():
    mutex = win32event.CreateMutex(None, False, "Local\\DiscordPresenceGUI")
    if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
        return None
    return mutex


def main():
    root = tk.Tk()
    mutex = single_instance()
    if mutex is None:
        root.withdraw()
        messagebox.showinfo(
            "Discord Presence",
            "App đang chạy rồi. Hãy tìm biểu tượng dưới khay hệ thống và bấm đúp để mở.",
        )
        return
    MainWindow(root, start_hidden="--minimized" in sys.argv)
    root.mainloop()


if __name__ == "__main__":
    main()