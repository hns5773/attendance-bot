# Telegram Attendance Bot 📱

**A stable, production-ready Telegram bot for employee attendance tracking with break management.**

---

## ✨ Features

### Core Functionality
- ✅ **Check-in/Check-out** - Commands: `上班`, `下班`, `in`, `out`, `IN`, `OUT`
- ✅ **WC Break Timer** - Commands: `WC`, `wc` (15 min limit, 2x per day)
- ✅ **CY Break Timer** - Commands: `CY`, `cy` (7 min limit, 5x per day)
- ✅ **Timer Stop** - Commands: `1` or `၁` (stop active timer and show duration)
- ✅ **Daily Query** - Commands: `/query` or `查询` (view today's attendance records)
- ✅ **Group Reports** - Command: `/report` (group summary)
- ✅ **Penalty System** - Automatic fines for exceeding break time limits
- ✅ **Myanmar Standard Time** - All timestamps in UTC+6:30
- ✅ **Clickable User Links** - User names link to Telegram profiles
- ✅ **Persistent Database** - SQLite with WAL mode for reliability
- ✅ **24/7 Auto-restart** - Supervisor process management

---

## 🚀 Quick Start

### Prerequisites
- Python 3.8+
- pip or pip3
- Linux/macOS server or VPS

### Installation

1. **Clone or extract the bot files:**
```bash
cd /path/to/attendance-bot
```

2. **Install dependencies:**
```bash
pip3 install -r requirements.txt
```

3. **Set environment variables:**
```bash
export BOT_TOKEN="your_telegram_bot_token_here"
export ADMIN_ID="your_telegram_admin_id"
export TELEGRAM_BOT_TOKEN="your_telegram_bot_token_here"
```

4. **Run the bot:**
```bash
python3 bot.py
```

---

## 🔧 Configuration

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `BOT_TOKEN` | Telegram bot token from BotFather | Required |
| `ADMIN_ID` | Your Telegram user ID (admin) | 8528093814 |
| `DB_PATH` | SQLite database file path | `attendance.db` |
| `PORT` | Port for webhook (if using) | 8000 |
| `WEBHOOK_URL` | Webhook URL (optional) | Empty |
| `TELEGRAM_BOT_TOKEN` | Same as BOT_TOKEN (for compatibility) | Required |

### Getting Your Bot Token

1. Open Telegram and search for **@BotFather**
2. Send `/start`
3. Send `/newbot` and follow instructions
4. Copy the token provided

### Getting Your Admin ID

1. Search for **@userinfobot** on Telegram
2. Send `/start`
3. Your ID will be displayed

---

## 📝 Usage Examples

### Check-in
```
User: 上班
Bot: ✅ 上班登记成功
     👤 操作人员: [User Name](tg://user?id=123456)
     📅 上班时间: 22/03/2026 08:00:00
     ⏱ 总工作时长: 0 小时 0 分钟 0 秒
     🚻 WC 次数: 0/2
     🌿 CY 次数: 0/5
     ❌ 罚款次数: 0
```

### WC Break
```
User: WC
Bot: ⏱ WC break started (15 min limit)
     ⏰ Timer: 00:00:15
```

### Stop Timer
```
User: 1
Bot: ⏹ WC break stopped
     ⏱ Duration: 5 minutes 30 seconds
```

### Query Today's Records
```
User: /query
Bot: 📋 Today's Attendance (22/03/2026)
     ✅ Check-in: 08:00:00
     🚻 WC: 2 times (10 min total)
     🌿 CY: 1 time (5 min)
     ⏱ Total work: 8 hours 45 minutes
```

---

## 🛠️ Deployment Options

### Option 1: Local Server / VPS (Recommended for 24/7)

#### Using Supervisor (Auto-restart)

1. **Install supervisor:**
```bash
sudo apt-get update
sudo apt-get install -y supervisor
```

2. **Create supervisor config:**
```bash
sudo nano /etc/supervisor/conf.d/attendance-bot.conf
```

3. **Add this configuration:**
```ini
[program:attendance-bot]
directory=/path/to/attendance-bot
command=python3 /path/to/attendance-bot/bot.py
autostart=true
autorestart=true
redirect_stderr=true
stdout_logfile=/var/log/attendance-bot.log
environment=BOT_TOKEN="your_token",ADMIN_ID="your_id"
```

4. **Start supervisor:**
```bash
sudo supervisorctl reread
sudo supervisorctl update
sudo supervisorctl start attendance-bot
```

5. **Check status:**
```bash
sudo supervisorctl status attendance-bot
```

#### Using Systemd

1. **Create service file:**
```bash
sudo nano /etc/systemd/system/attendance-bot.service
```

2. **Add this configuration:**
```ini
[Unit]
Description=Telegram Attendance Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/path/to/attendance-bot
Environment="BOT_TOKEN=your_token"
Environment="ADMIN_ID=your_id"
ExecStart=/usr/bin/python3 /path/to/attendance-bot/bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

3. **Enable and start:**
```bash
sudo systemctl daemon-reload
sudo systemctl enable attendance-bot
sudo systemctl start attendance-bot
```

4. **Check status:**
```bash
sudo systemctl status attendance-bot
```

### Option 2: Docker Deployment

1. **Build Docker image:**
```bash
docker build -t attendance-bot .
```

2. **Run container:**
```bash
docker run -d \
  -e BOT_TOKEN="your_token" \
  -e ADMIN_ID="your_id" \
  -v /path/to/data:/app/data \
  --restart always \
  --name attendance-bot \
  attendance-bot
```

### Option 3: Cloud Platforms

#### Railway.app
- Requires valid API token
- Supports GitHub integration
- Free tier available

#### Render.com
- Free tier with auto-sleep
- Supports GitHub integration
- Easy deployment

#### Heroku (Deprecated)
- No longer offers free tier
- Consider alternatives

---

## 📊 Database Schema

The bot uses SQLite with the following tables:

### `attendance` table
```sql
CREATE TABLE attendance (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    user_name TEXT,
    check_in TIMESTAMP,
    check_out TIMESTAMP,
    work_duration_seconds INTEGER,
    wc_count INTEGER,
    cy_count INTEGER,
    penalty_count INTEGER,
    date DATE
)
```

### `active_timers` table
```sql
CREATE TABLE active_timers (
    user_id INTEGER PRIMARY KEY,
    timer_type TEXT,
    start_time TIMESTAMP,
    limit_minutes INTEGER
)
```

---

## 🔍 Monitoring & Logs

### View logs (Supervisor)
```bash
sudo tail -f /var/log/attendance-bot.log
```

### View logs (Systemd)
```bash
sudo journalctl -u attendance-bot -f
```

### View logs (Docker)
```bash
docker logs -f attendance-bot
```

### Check database
```bash
sqlite3 attendance.db
> SELECT * FROM attendance;
> .quit
```

---

## 🐛 Troubleshooting

### Bot not responding
1. Check if bot is running: `ps aux | grep bot.py`
2. Verify token is correct: `curl https://api.telegram.org/botYOUR_TOKEN/getMe`
3. Check logs for errors
4. Restart bot: `sudo supervisorctl restart attendance-bot`

### Database locked error
```bash
# Reset database
rm attendance.db
# Bot will recreate it on restart
```

### High CPU usage
- Check for infinite loops in logs
- Verify polling vs webhook mode
- Restart bot process

### Timezone issues
- Bot uses Myanmar Standard Time (UTC+6:30)
- Verify server timezone: `date`
- All timestamps stored in UTC+6:30

---

## 📋 Commands Reference

| Command | Alias | Function |
|---------|-------|----------|
| `上班` | `in`, `IN` | Check-in |
| `下班` | `out`, `OUT` | Check-out |
| `WC` | `wc` | WC break timer |
| `CY` | `cy` | CY break timer |
| `1` | `၁` | Stop active timer |
| `/query` | `查询` | View today's records |
| `/report` | - | Group summary |
| `/start` | - | Show help |

---

## 📞 Support

For issues or questions:
1. Check logs for error messages
2. Verify all environment variables are set
3. Ensure bot token is valid
4. Test connectivity: `curl https://api.telegram.org/botYOUR_TOKEN/getMe`

---

## 📄 License

This bot is provided as-is for internal use.

---

## 🎯 Performance Notes

- **Polling Mode**: Uses long polling (less stable, higher CPU)
- **Webhook Mode**: Uses webhooks (more stable, requires public URL)
- **Database**: SQLite with WAL mode for concurrent access
- **Concurrency**: Thread-safe database operations
- **Memory**: ~50-100MB typical usage
- **Uptime**: 24/7 with auto-restart enabled

---

**Last Updated:** March 22, 2026  
**Bot Version:** 1.0 (Stable)  
**Python Version:** 3.8+
