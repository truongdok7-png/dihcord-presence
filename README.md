# Discord Presence

Ứng dụng Windows có giao diện (Tkinter) hiển thị **Rich Presence** lên Discord theo những gì bạn đang xem/nghe, thay thế PreMiD bằng một file `.exe` duy nhất. Có thể chạy kèm bot Discord **Nino** (Repo đã có) và điều khiển bot ngay trong app.

## ✨ Tính năng

- **Đọc nhạc/video đang phát** qua Windows Media Session (SMTC): tên bài, nghệ sĩ/kênh, vị trí, thời lượng.
- **Nhận diện trang web** từ tiêu đề cửa sổ trình duyệt (Chrome, Edge, Firefox, Brave, Opera, Vivaldi) và thanh địa chỉ (cần `uiautomation`). Tự tách số tập/mùa (“Tập 12”, “S2E5”...).
- **Danh sách trang web tùy chỉnh**: mỗi trang có kiểu hiển thị (Đang xem / Đang nghe / Đang chơi), dòng 1, dòng 2, ảnh lớn, đồng hồ riêng.
- **Favicon & nút bấm** dưới thẻ Discord, hỗ trợ biến `{title} {artist} {site} {domain} {url} {title_q} {artist_q}`.
- **Thông tin video**: ảnh thu nhỏ YouTube, caption/tác giả TikTok qua oEmbed.
- **Chặn từ khóa**: tab/bài hát chứa từ khóa sẽ không hiện lên Discord. Không bao giờ lộ tab riêng tư/ẩn danh.
- **Trạng thái rảnh**: mặc định hoặc *rảnh tùy chỉnh* dùng Client ID của app/bot khác, có thanh thời gian.
- **Giờ yên lặng**, tự ẩn khi không thao tác sau N phút.
- **Giao diện**: ảnh nền tùy chỉnh (độ tối/mờ), chế độ Tối/Sáng, cửa sổ thu nhỏ luôn nằm trên cùng, thu xuống khay hệ thống, khởi động cùng Windows, thông báo nổi khi đổi trạng thái.
- **Xuất/nhập cấu hình** để sao lưu hoặc chuyển máy.
- **Tab Bot Nino**: bật/tắt/khởi động lại bot, tự bật bot cùng app, xem log bot và mở dashboard điều khiển bot.

## 📋 Yêu cầu

- Windows 10/11
- Python 3.10+ (nếu chạy từ mã nguồn)
- Ứng dụng Discord đang mở trên máy
- Một **Application** trên [Discord Developer Portal](https://discord.com/developers/applications) để lấy Client ID
- *(Tùy chọn)* [Node.js LTS](https://nodejs.org) nếu muốn dùng tab Bot Nino

## 🚀 Cài đặt & chạy

### 1. Tạo Application trên Discord

1. Vào Developer Portal → **New Application**, đặt tên (tên này sẽ hiện trên thẻ, ví dụ “Đang xem **Tên-app**”).
2. Copy **Application ID** (tab *General Information*) → đây là `client_id`.
3. *(Tùy chọn)* Tab **Rich Presence → Art Assets**: tải ảnh lên với tên (key) ví dụ `logo` để dùng làm ảnh lớn mặc định.

### 2. Chạy từ mã nguồn

```bash
git clone <url-repo-của-bạn>
cd <thư-mục-repo>
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Lần đầu chạy, app tự tạo `config.json` với giá trị mặc định. Vào tab **Cài đặt** nhập **Client ID**, rồi bấm **Bật Presence** ở tab Tổng quan.

> Muốn cấu hình sẵn bằng tay: `copy config.example.json config.json` rồi sửa `client_id`.

### 3. Build ra file .exe

```bash
pyinstaller DiscordPresence.spec
```

File nằm ở `dist\DiscordPresence.exe`. Để app có biểu tượng riêng, đặt file `app.ico` cạnh `main.py` / `.exe` (không có thì dùng hình vẽ mặc định). `config.json` và `background.jpg` sẽ được tạo cạnh file exe.

## ⚙️ Cấu hình chính

Phần lớn chỉnh trực tiếp trong giao diện; file `config.json` chỉ cần biết khi muốn sửa tay:

| Khóa | Mô tả |
|------|-------|
| `client_id` | Application ID của Discord (**bắt buộc**) |
| `interval_seconds` | Chu kỳ cập nhật trạng thái (giây) |
| `large_image` | Key ảnh lớn mặc định (đã upload ở Art Assets) |
| `blacklist_keywords` | Từ khóa chặn, không phân biệt hoa thường (vd: `bank`, `mail`, `password`) |
| `sites` | Danh sách trang web được nhận diện (sửa trong tab **Trang web**) |
| `buttons` | Tối đa 2 nút dưới thẻ Discord (nhãn + link) |
| `idle_*` / `idle_custom_*` | Trạng thái rảnh mặc định / tùy chỉnh bằng Client ID khác |
| `quiet_enabled`, `quiet_from`, `quiet_to` | Giờ yên lặng |
| `start_with_windows`, `minimize_to_tray` | Hành vi của app |
| `bot_auto_start` | Tự bật bot Nino khi mở app |

Xem mẫu đầy đủ trong `config.example.json`.

## 🤖 Dùng cùng bot Nino (tùy chọn)

1. Lấy mã nguồn bot Nino và đặt vào thư mục tên **`bot`** nằm **cạnh** `main.py` / `DiscordPresence.exe`.
2. Trong thư mục `bot`, tạo `config.json` riêng của bot (xem README của bot).
3. Mở tab **Bot Nino** → **Bật bot**. Lần đầu app tự chạy `npm install`.
4. Bấm **Mở dashboard** để mở trang điều khiển tại `http://127.0.0.1:3000` (chỉ truy cập được từ máy bạn).

Có thể nhét sẵn `node.exe` vào `bot\node\` để không cần cài Node.js. Bot được chạy trong Job Object nên sẽ tự tắt khi app đóng đột ngột.

## 🔒 Quyền riêng tư

- App chỉ đọc tiêu đề cửa sổ trình duyệt và thông tin media đang phát trên máy bạn, rồi gửi lên Discord qua IPC cục bộ.
- Hãy dùng **Chặn từ khóa** cho những trang bạn không muốn hiển thị.
- `config.json` chứa Client ID, link mạng xã hội và vị trí cửa sổ nên đã được `.gitignore`. Đừng commit file này nếu bạn public repo.

## 🗂️ Cấu trúc

| File | Vai trò |
|------|---------|
| `main.py` | Toàn bộ ứng dụng (giao diện, đọc media, Rich Presence, quản lý bot) |
| `DiscordPresence.spec` | Cấu hình build PyInstaller |
| `config.example.json` | Mẫu cấu hình |
| `requirements.txt` | Thư viện Python |

## ❓ Gặp lỗi

- **Không hiện trên Discord**: kiểm tra Discord desktop đang mở, Client ID đúng, và bật *Hiển thị hoạt động hiện tại* trong Discord → Cài đặt → Quyền riêng tư hoạt động.
- **Không đọc được địa chỉ trang**: `pip install uiautomation`.
- **Ảnh lớn không hiện**: key ảnh phải trùng tên ảnh đã upload ở Art Assets (ảnh mới có thể mất vài phút mới có hiệu lực).
- **Bot không bật**: cài Node.js LTS hoặc kiểm tra thư mục `bot` đã đúng chỗ, xem tab **Log bot**.

# Repo được làm lúc rảnh nên chắc chắn có sai sót chỉ dùng với mục đích giải trí. Thanks
