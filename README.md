# SJTU-交我办运动场馆预约/研究生自动抢课
## 交我办运动场馆预约
配置环境
```bash
# 使用虚拟环境
sudo apt update
sudo apt install python3-full python3-venv
python3 -m venv .venv
# 安装OCR组件
sudo apt install tesseract-ocr  # In windows, `choco install tesseract`
# 安装依赖
source .venv/bin/activate
pip install selenium pillow pytesseract opencv-python numpy
```
自动预约（自动尝试至多5次OCR识别与AJ-Captcha-blockPuzzle与AJ-Captcha-clickWord）
```bash
# 立刻预约（需要替换为自己的JAccount账户名和密码）
python main.py --user '...' --password '...' --date 2026-11-30 --venue '学生中心' --item-name '交谊厅' --period 14 --test

# 正式模式：默认在每日 12:00-12:10 窗口内反复尝试
python main.py --user '...' --password '...' --date 2026-11-26 --venue '学生中心' --item-name '健身房' --period 9,13,14

# 监控模式：拉起后每隔1分钟一直反复监测，直到监测目标可预约就发送邮件通知
python main.py --user '...' --password '...' --date 2026-11-30 --venue '学生中心' --item-name '交谊厅' --period 14,15 --only-moniter --monitor-interval 60 --monitor-repeat --smtp-user ... --smtp-password ... --smtp-host ... --smtp-port ... --mail-to ... --headless   # 最好nohop后台运行
```
参考仓库：https://github.com/Chen-WH/SJTU-Sports.git
## 研究生自动抢课
首先点开选课网站[https://yjsxk.sjtu.edu.cn/yjsxkapp/sys/xsxkapp/course.html](https://yjsxk.sjtu.edu.cn/yjsxkapp/sys/xsxkapp/course.html)，登录之后，按F12键，然后选择“应用程序” - “存储” - “Cookie” - “https://yjsxk.sjtu.edu.cn/” - “GS_SESSIONID”，复制GS_SESSIONID的值（一串数字+字母组合），例如`0172d7897d3a86a7e657f48160683516`。
你想抢的课程是，比如《GE6022-人工智能交互技术（GE6022-41000-M01）》
```bash
# 首先看你需要选的班级和课序号在查询到的列表里面的第几个
python3 course.py -s 0172d7897d3a86a7e657f48160683516 -w GE6022 --list
# 如果是查询到的列表首个，则-i 0即可，每180s刷新一次
python3 course.py -s 0172d7897d3a86a7e657f48160683516 -w GE6022 -i 0 --interval 180
```
刷新频率太高会被ban，太低可能选不上，如果选课在早上10:00进行，那么可以在9:59分拉起自动脚本，脚本会在9:59:38之前每5s刷新一次，在9:59:55之前每3s刷新一次，在9:59:55之后每1s刷新一次。这些时间节点和刷新频率都可以在[代码](course_auto.py)里面修改
```bash
python3 course_auto.py -s 0172d7897d3a86a7e657f48160683516 -w GE6022 -i 0
```
注意，Cookie里面的GS_SESSIONID每隔一段时间大约2h就会失效，需要重新复制过去并重新启动命令。
