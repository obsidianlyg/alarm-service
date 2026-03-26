
当前文件主要是通过关键字监听指定路径下的报错内容，通过钉钉或者企业微信的webhook推送报错消息。

依赖第三方库
watchdog与logging

wanning.py和risk_alarm.py都为告警服务

wanning为单文件监听

risk_alarm.py为多文件监听，可以配置关键字排除

都已加入日志模块

有守护进程文件-wanning.service

需要修改两个位置

WorkingDirectory 工作目录

ExecStart 启动命令

修改后可以直接 `cp` 到 `/etc/systemd/system` 文件夹中

加入cron定时任务 每天凌晨1点重启服务 (也可以设置每小时重启一次)

crontab -e

修改定时任务

```
0 1 * * * sudo /usr/bin/systemctl restart wanning.service
```
