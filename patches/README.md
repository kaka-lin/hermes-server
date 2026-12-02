# 上游原始碼修補

對上游 image 原始碼的修改，以 unified diff 維護，build 時由 [`apply.py`](apply.py) 套用到容器內的 `/opt/hermes`。`apply.py` 是冪等的，已套用的會跳過，context 不符時讓 build 失敗。

## 檔案

- `*.patch`：每個修改一個 diff，單一真相來源，可以直接附在 PR 或分享。
- `apply.py`：泛用 applier，讀 `*.patch`，冪等套用，context 不符時明確報錯。
- `.src/`：重算 diff 用的本機工作區（不進版控，用時再生）。

## 對應的版本

patch 對應 `config/compose.env` 的 `HERMES_VERSION`。換版本後套不上時，照[重算](#重算或新增-patch)的步驟對新版本重做。

## 現有 patch

### `dingtalk-send-routing.patch`

改 `plugins/platforms/dingtalk/adapter.py`，讓 `send_message` 能送到指定的 DingTalk 群組：

- 註冊上游的 `target_ref_syntax_fn=parse_nonempty`，`dingtalk:cidXXXX==` 才會被當成明確目標，不會回 `Could not resolve`。
- 純文字 `send_message` 走的 `_standalone_send` 先試官方機器人 API `groupMessages/send`，沒確認送達才退回單一群組的 `DINGTALK_WEBHOOK_URL`。
- live adapter 對 `cid` 群組沒有 session webhook 時也走機器人 API。

回歸測試：[`test_dingtalk_send_routing.py`](../tests/test_dingtalk_send_routing.py)。

### `dingtalk-soft-newlines.patch`

改 `plugins/platforms/dingtalk/adapter.py`。DingTalk 的 Markdown 訊息會把單一換行併成同一段，每句一行的貼文、清單式回報都會擠成一行：

- `_normalize_markdown` 在「下一行也有字」的行尾加兩個空格（Markdown 的強制換行）。空行、最後一行、本來就有強制換行的行不動，``` 區塊內的程式碼也不動。
- `_standalone_send` 送出前也呼叫 `_normalize_markdown`。排程腳本的 `hermes send` 走這條路，上游原本沒有處理。

這個 diff 是在 `dingtalk-send-routing.patch` 套用後的檔案上算的，檔名排在它後面，`apply.py` 依檔名順序套用。重算時 `a/` 要先套上 routing patch。

回歸測試：[`test_dingtalk_soft_newlines.py`](../tests/test_dingtalk_soft_newlines.py)。

### `dingtalk-upload-images.patch`

改 `plugins/platforms/dingtalk/adapter.py` 的 `send_image_file`。上游寫死回傳失敗（session webhook 只能送文字和 Markdown），agent 回覆裡 `MEDIA:` 附的本機圖片在 DingTalk 一律收不到：

- 先用 Client ID / Secret 換的 access token，把圖上傳到 `oapi.dingtalk.com/media/upload`（`type=image`），拿到 `media_id`。
- **圖文一則**：覆寫 `_extract_response_content`，上游把回覆拆成文字和附件後，把 `MEDIA:` 圖片以 `![image](media_id)` 接回文字，整則用原本的 Markdown 回覆送出（session webhook 和機器人 API 的 Markdown 都認 `media_id`，實測過）。`[[as_document]]` 時不合併。
- **上傳失敗或走其他路徑時**，圖片留在附件清單，改由 `send_image_file` 用機器人 API 另外送 `sampleImageMsg`：私訊用 `robot/oToMessages/batchSend` 送給發話人的 staff ID，群組用 `robot/groupMessages/send` 送到 `openConversationId`。私訊和群組的 chat id 都是 `cid` 開頭，所以用 adapter 記住的最近一則訊息的 `conversation_type` 判斷；沒有紀錄時當群組送。

排程的 `hermes send`（`_standalone_send`）傳圖沒有實作。這個 diff 是在 `dingtalk-soft-newlines.patch` 套用後的檔案上算的，檔名排在它後面。

回歸測試：[`test_dingtalk_upload_images.py`](../tests/test_dingtalk_upload_images.py)。

### `discord-image-caption.patch`

改 `plugins/platforms/discord/adapter_media.py`。上游把回覆拆成文字和附件後，先送文字，再把 `MEDIA:` 圖片另外送一則（說明是空的），貼文和配圖變成兩則訊息。

`DiscordMediaMixin` 覆寫 `_extract_response_content`：回覆有 `MEDIA:` 本機圖片、文字不超過單則上限（`MAX_MESSAGE_LENGTH`，2000 字）時，把文字搬成第一張圖的說明，文字那則不送。`send_multiple_images` 本來就把第一個說明當訊息內文，所以送出來是一則有內文又附圖的訊息。文字超過上限、`[[as_document]]`、沒有本機圖片時照上游分開送。

回歸測試：[`test_discord_image_caption.py`](../tests/test_discord_image_caption.py)。

### `control-socket-stale-inode.patch`

改 `gateway/control_socket.py`。容器沒有正常結束時，data dir 會留下 `gateway.sock`。在 Docker Desktop 的 bind mount 上，新容器 stat 不到也刪不掉它，bind 回 `EADDRINUSE`，gateway 每次啟動都失敗、被 s6 無限重啟。

上游遇到「不支援建 socket」的錯誤時，會改在容器內的暫存目錄 listen，並在 data dir 放指標檔讓 CLI 找到 gateway，但刻意排除 `EADDRINUSE`。這個 patch 讓「`EADDRINUSE` 且容器內 stat 不到那個路徑」也走同一個 fallback；真的有另一個 gateway 在跑時，它的 socket 看得到，照樣報錯。

舊版 Docker Desktop（實測 4.41.2）的 bind mount 不准建 socket，回的是 `EPERM` 而不是上游認得的 `EOPNOTSUPP`，所以 `EPERM` 也走同一個 fallback。另一個 gateway 在跑時只會回 `EADDRINUSE`，不受影響。

回歸測試：[`test_control_socket_stale_inode.py`](../tests/test_control_socket_stale_inode.py)。

### `watchdog-tick-socket-fallback.patch`

改 `gateway/shutdown_watchdog.py`。gateway 的 watchdog 在 data dir 建一個 unix socket，用來確認 event loop 沒有卡死。在同樣不准建 socket 的 bind mount 上，上游只印 warning 和 traceback，watchdog 就失去卡死偵測。

上游對 Windows 和路徑過長的情況，已經改用容器內 `127.0.0.1` 的隨機 TCP port，而且 liveness probe 會優先讀 heartbeat 裡的 `loop_tick_tcp_port`。這個 patch 讓 unix socket bind 失敗時也走這條路。這個 port 不對外發布，跟 `HERMES_BIND_ADDR` 無關。

回歸測試：[`test_watchdog_tick_socket_fallback.py`](../tests/test_watchdog_tick_socket_fallback.py)。

DingTalk SDK 不是 patch，而是 Dockerfile 在 build 時從上游 lockfile 的 `dingtalk` extra 安裝；原因與症狀見 [`skills/patch-dingtalk/SKILL.md`](../skills/patch-dingtalk/SKILL.md)。

## 重算或新增 patch

pristine 來源一律取自 pin 版本的 image，不從 GitHub 抓，否則 diff 會混入無關的版本差異：

```bash
TAG="$(sed -n 's/^HERMES_VERSION=//p' config/compose.env)"
P=plugins/platforms/dingtalk/adapter.py    # 相對 /opt/hermes 的路徑
mkdir -p "patches/.src/a/$(dirname "$P")" "patches/.src/b/$(dirname "$P")"
docker run --rm --entrypoint cat "nousresearch/hermes-agent:${TAG}" "/opt/hermes/$P" > "patches/.src/a/$P"
cp "patches/.src/a/$P" "patches/.src/b/$P"
# 編輯 patches/.src/b/$P
( cd patches/.src && diff -u "a/$P" "b/$P" ) > patches/my-fix.patch || true
```

`b/` 必須基於同一個 pin 的版本改出，否則 diff 會混入無關的上游版本差異。

## 套用與驗證

```bash
HERMES_ROOT=/path/to/hermes python3 patches/apply.py    # 在本機對某個原始碼樹套用
python3 tests/test_patch_apply.py                        # apply.py 的煙霧測試
```

build 時的套用見根目錄的 [Dockerfile](../Dockerfile)。改完 patch 用 `./hermes-build.sh` 重建，再跑對應的回歸測試。

## PR 回上游或分享

`.patch` 本身就是 diff：可以附在 PR，或用 `git format-patch` 的形式送出。分享給別人時，讓對方在 Hermes 安裝根目錄執行 `git apply <file>.patch` 或 `patch -p1 < <file>.patch`。
