import time
import urllib.request, json
import os
import urllib.error

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# 假设 logger_module 已经定义并可用
from logger_module import LoggerManager 

"""
这个文件的问题是，如果出现删除整个文件内容的情况，会很长一段时间监测不到内容
由于文件检测定位是之前的末尾的位置，末尾之前的内容是监测不到的
解决方案，定时重启，每小时重启一次
"""

# --- 配置参数 ---
# 这里必须是绝对路径
filename = '/Users/zl/Documents/other/alarm/test.log'
# 注意：这里使用钉钉或者企业微信的WebHook。
baseUrl = 'https://oapi.dingtalk.com/robot/send?access_token='
access_token = 'bb817f619760bd111a3bf141b3acb36b79c5b2f71f9bc7d512205f6fc138d6f6'
# 再往下展示多少行
show_line = 2
# 前缀标志
perfix = 'app'
# 日志中用于触发报警的标签
ERROR_TAG = '-ERROR' 

# 自定义日志文件夹以及文件名
# 这里的 logger 用于记录监控脚本本身的运行状态和报警发送结果
logger = LoggerManager.get_logger(log_dir=perfix + "_alarm_logs", log_name=perfix + ".log")

def handlerMessage(message):
    """
    处理消息，提取 ERROR 后的内容并添加报警前缀。
    改进：使用 find() 代替 split()/join() 确保健壮性。
    """
    header = "[" + perfix + "-alert]"
    s = str(message)
    
    if ERROR_TAG in s:
        # 找到第一个 ERROR_TAG 的位置，从该位置之后开始截取
        try:
            index = s.find(ERROR_TAG) + len(ERROR_TAG)
            # 截取后去除可能存在的空白字符
            return header + s[index:].strip()
        except ValueError:
            # 理论上不会发生，因为前面已经检查了 ERROR_TAG
            return header + s
    else:
        return header + s

def send_alert(message):
    """
    发送钉钉报警消息，并增加了错误处理和状态码检查。
    """
    # 消息体格式
    send_data = {'msgtype': 'text', 'text': {'content': handlerMessage(message)}}
    url = baseUrl + access_token
    
    # 准备请求
    req = urllib.request.Request(url, 
                                 data=json.dumps(send_data).encode('utf-8'), 
                                 headers={'Content-Type': 'application/json'})

    try:
        # 发送请求，并使用 with 语句确保连接关闭
        with urllib.request.urlopen(req) as response:
            response_body = response.read()
            response_json = json.loads(response_body.decode('utf-8'))
            
            # 检查钉钉 API 返回的 errcode
            if response_json.get('errcode') == 0:
                logger.info(f"Alert sent successfully. DingTalk Response: {response_json}")
            else:
                # 钉钉 API 报错（如频率限制、参数错误等）
                logger.error(f"DingTalk API Error: code={response_json.get('errcode')}, message={response_json.get('errmsg')}. Failed to send alert.")
            
    except urllib.error.HTTPError as e:
        # 处理 HTTP 状态码错误 (如 429 Too Many Requests)
        logger.error(f"HTTP Error during alert: {e.code} {e.reason}. Response body: {e.read().decode()}")
    except urllib.error.URLError as e:
        # 处理网络连接错误 (如 DNS 失败，连接超时)
        logger.error(f"Network or URL Error during alert: {e.reason}")
    except json.JSONDecodeError:
        logger.error(f"Failed to decode DingTalk response body.")
    except Exception as e:
        logger.error(f"Unexpected error during alert sending: {e}")


class LogFileHandler(FileSystemEventHandler):
    """
    文件系统事件处理器，增强了对日志轮转的处理。
    """
    def __init__(self, filepath):
        self.filepath = filepath
        self.file = self._open_file(filepath) # 使用新的打开文件方法

    def _open_file(self, path):
        """打开文件并将指针移动到末尾"""
        try:
            f = open(path, 'r')
            f.seek(0, os.SEEK_END)
            logger.info(f"Successfully opened/reopened log file: {path}")
            return f
        except FileNotFoundError:
            logger.warning(f"Log file not found: {path}. Waiting for creation.")
            return None
        except Exception as e:
            logger.error(f"Error opening log file {path}: {e}")
            return None

    def _reopen_file_if_closed(self):
        """安全地关闭旧文件，并尝试重新打开目标文件"""
        if self.file:
            try:
                self.file.close()
            except Exception:
                pass # 忽略关闭文件时的错误
        
        self.file = self._open_file(self.filepath)


    def on_modified(self, event):
        if event.src_path == self.filepath and self.file:
            self.check_for_errors()
        elif event.src_path == self.filepath and not self.file:
             # 如果文件句柄丢失，尝试重新打开
             self._reopen_file_if_closed()
             if self.file:
                 self.check_for_errors()


    def on_created(self, event):
        # 文件创建事件 (通常发生在日志轮转后，新文件生成)
        if event.src_path == self.filepath:
            self._reopen_file_if_closed()
            self.check_for_errors()

    def on_deleted(self, event):
        # 文件删除事件 (通常发生在日志轮转)
        if event.src_path == self.filepath:
            logger.warning(f"Target log file deleted: {self.filepath}. Waiting for new file creation...")
            if self.file:
                self.file.close()
                self.file = None

    def on_moved(self, event):
        # 文件移动事件 (日志轮转的核心步骤：将旧文件重命名)
        if event.src_path == self.filepath:
            logger.warning(f"Target log file moved: {event.src_path} -> {event.dest_path}. Reopening...")
            # 目标文件被移动后，我们需要重新指向新的同名文件
            self._reopen_file_if_closed()
            self.check_for_errors()

    def check_for_errors(self):
        if not self.file:
            return

        # 读取文件中的每一行
        for line in self.file:
            # 如果发现 ERROR_TAG，则触发报警
            if ERROR_TAG in line:
                error_string = line.strip()
                # 读取并打印之后的上下文行
                for _ in range(show_line):
                    # readline() 是阻塞的，但由于我们在 on_modified 中调用，通常数据已就绪
                    next_line = self.file.readline() 
                    if next_line:
                        error_string = error_string + '\n' + next_line.strip()
                    else:
                        break # 文件结束
                
                # 记录到监控日志
                logger.info(f"Detected Error (Context follows): \n{error_string}")
                
                # 发送报警
                send_alert(error_string)

if __name__ == "__main__":
    # 监控的路径应该是日志文件所在的目录
    # 确保 filename 包含了相对或绝对路径
    path_to_watch = filename 
    watch_dir = os.path.dirname(path_to_watch) or '.' # 如果是当前目录，则为 '.'

    # 初始化并启动 watchdog
    event_handler = LogFileHandler(path_to_watch)
    observer = Observer()
    observer.schedule(event_handler, path=watch_dir, recursive=False)
    logger.info(f"{perfix}:启动日志文件监控服务，监控目录: {watch_dir}")

    try:
        observer.start()
        # 守护进程模式
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info(f"{perfix}:收到中断信号，停止监听服务。")
        observer.stop()
    except Exception as e:
        logger.error(f"Observer encountered a critical error: {e}")
        observer.stop()
    finally:
        observer.join()