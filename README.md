# 云上发布说明：手机可看、每天自动更新的职位看板

看板是纯静态 HTML（无后端、无数据库、无个人手机号/邮箱），任何静态托管都能放。压缩包 `deploy-kit.zip` 里已包含：
- `index.html`：站点首页，自动跳转到手机版看板
- `mobile-board.html`：手机优先卡片式看板
- `太原英语教师学管师-每日职位看板.html`：电脑宽屏版（可单独分享）
- `work/job_board.py` + `work/build_mobile_board.py`：抓取与生成脚本（仅用 Python 标准库）
- `.github/workflows/daily.yml`：GitHub Actions 每日定时刷新配置（北京时间 09:00）

## 方案 A：GitHub Pages + Actions（免费，真·云端每日自动更新，推荐）

1. 打开 https://github.com/new ，新建一个仓库，例如 `taiyuan-job-board`，设为 **Public**（Private 需付费才能开 Pages），不要勾选 README。
2. 把 `deploy-kit.zip` 解压，将里面所有文件（含隐藏目录 `.github`）上传到这个仓库并 Commit。
   - 网页上传不会带隐藏文件夹：更简单的做法是本地解压后执行
     `git init && git add . && git commit -m init && git remote add origin https://github.com/<你的用户名>/taiyuan-job-board.git && git push -u origin main`
3. 仓库 → **Settings → Pages → Source** 选 `main` 分支根目录，保存。约 1–2 分钟后得到公开网址：
   `https://<你的用户名>.github.io/taiyuan-job-board/`
4. 仓库 → **Actions** → 确认 "每日更新太原职位看板" 已启用；可点 **Run workflow** 立刻手动刷新一次验证。
5. 手机浏览器打开该网址，可「添加到主屏幕」，像 App 一样每天点开。

> 注意：GitHub Actions 的境外 IP 访问智联招聘偶发受限；若首次手动运行失败，可改用方案 B（国内云函数），或保留本机的每日推送作兜底。定时任务在 GitHub 上可能延迟数分钟触发，属正常现象。

## 方案 B：腾讯云 CloudBase / 云函数（国内 IP 更稳，免费额度内）

1. 登录 https://console.cloud.tencent.com/tcb 开通环境，选择「静态网站托管」。
2. 上传 `index.html`、`mobile-board.html`、`太原英语教师学管师-每日职位看板.html`，获得公网域名。
3. 新建定时云函数（SCF，Python 3.12，定时 0 0 9 * * * *），把 `work/job_board.py` 与 `work/build_mobile_board.py` 作为函数代码，函数入口调用 `job_board.main()`，并将生成的 HTML 写回静态托管目录（或对象存储 COS，开启静态网站访问）。
4. 具体控制台操作以腾讯云当前界面为准；这一步需要你的云账号授权，我不能直接代登录。

## 方案 C：任意静态托管 + 本机定时推送（最省事）

把 `index.html` 与 `mobile-board.html` 拖到 Netlify Drop / Cloudflare Pages / 阿里云 OSS / 自己的服务器即可获得网址；然后在本机配 macOS 定时任务，每天抓取后覆盖上传：

```bash
# 编辑 crontab：crontab -e，加入一行（每天 09:00）
0 9 * * * /Users/zhengwei/Desktop/简历助手/work/run_daily_board.sh
```

## 同一 Wi-Fi 临时手机入口（已在运行，无需账号）

Mac 保持开机且手机连同一 Wi-Fi 时，直接打开：
`http://192.168.1.7:8765/`

这是局域网地址，不是公网；换网络或 Mac 休眠后不可访问。

## 隐私与免责

- 看板不含手机号、微信号、邮箱；页脚仅写"本人真实资质与经历"，公开托管安全。
- 若希望完全不出现姓名，本手机版已匿名处理；宽屏版如要公开请先删除页脚姓名。
- 所有职位来自招聘平台公开页面，匹配分为辅助排序；投递前请点原链接核实薪资、职责与机构资质。
