import time
import urllib.request, json
import os
import urllib.error

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

from logger_module import LoggerManager  # Assuming this module is available

# --- Configuration ---
# 这里必须是绝对路径
log_files_to_watch = [
    # '/data/logs/risk/risk-8082.log',
    # '/data/logs/risk/risk-8083.log'
    '/Users/zl/Documents/other/alarm/test.log',
    '/Users/zl/Documents/other/alarm/test1.log'
]

# access_token 是企业微信机器人的 key
# baseUrl = 'https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key='
# access_token = ''
baseUrl = 'https://oapi.dingtalk.com/robot/send?access_token='
access_token = ''
show_line = 0  # Number of lines to show after an ERROR
prefix = 'risk'  # General prefix for the monitor service
# 日志中用于触发报警的标签 (保持一致性)
ERROR_TAG = '-ERROR'

# --- New Configuration: Exclude Keywords ---
# Define a list of keywords. If any of these keywords are found in an ERROR line,
# that ERROR will be excluded from sending an alert. Case-sensitive.
exclude_keywords = [
    '模型调用失败'
    # Add more keywords to exclude as needed
]

# --- Logger Setup ---
# 这里的 logger 用于记录监控脚本本身的运行状态和报警发送结果
logger = LoggerManager.get_logger(log_dir=prefix + "_alarm_logs", log_name=prefix + ".log")


# --- Alerting Functions ---
def handlerMessage(message):
    """
    处理消息，提取 ERROR 后的内容并添加报警前缀。
    使用 find() 代替 split()/join() 确保健壮性。
    """
    header = "[" + prefix + "-alert]"
    s = str(message)
    
    if 'ERROR' in s:
        # 找到第一个 'ERROR' 的位置，从该位置开始截取 (包含 ERROR 关键字)
        try:
            index = s.find('ERROR')
            error_content = s[index:]
            return header + error_content
        except ValueError:
            return header + s
    else:
        return header + s


def send_alert(message):
    """
    发送报警消息，并增加了错误处理和状态码检查。
    """
    # 消息体格式
    send_data = {'msgtype': 'text', 'text': {'content': handlerMessage(message)}}
    # Webhook URL
    url = baseUrl + access_token

    try:
        req = urllib.request.Request(url, data=json.dumps(send_data).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'})
        
        # 发送请求，并使用 with 语句确保连接关闭
        with urllib.request.urlopen(req) as response:
            response_data = response.read().decode('utf-8')
            response_json = json.loads(response_data)
            
            # 检查企业微信 API 返回的 errcode (0 表示成功)
            if response_json.get('errcode') == 0:
                logger.info(f"Alert sent successfully. WeCom Response: {response_json}")
            else:
                # API 报错（如频率限制、参数错误等）
                logger.error(f"WeCom API Error: code={response_json.get('errcode')}, message={response_json.get('errmsg')}. Failed to send alert.")
            
    except urllib.error.HTTPError as e:
        # 处理 HTTP 状态码错误
        logger.error(f"HTTP Error during alert: {e.code} {e.reason}. Response body: {e.read().decode()}")
    except urllib.error.URLError as e:
        # 处理网络连接错误
        logger.error(f"Network or URL Error during alert: {e.reason}")
    except json.JSONDecodeError:
        logger.error(f"Failed to decode WeCom response body: {response_data}")
    except Exception as e:
        logger.error(f"Unexpected error during alert sending: {e}")


# --- Log File Handler Class ---
class LogFileHandler(FileSystemEventHandler):
    """
    文件系统事件处理器，针对单个文件进行监控。
    增强了对日志轮转的处理。
    """

    def __init__(self, filepath):
        self.filepath = filepath
        self.file_object = None
        self._initialize_file_pointer()
        logger.info(f"Initialized handler for: {self.filepath}")

    def _initialize_file_pointer(self):
        """Initializes or re-initializes the file pointer, seeking to the end."""
        if self.file_object:
            try:
                self.file_object.close()
            except Exception:
                pass # 忽略关闭错误

        try:
            self.file_object = open(self.filepath, 'r')
            self.file_object.seek(0, os.SEEK_END)  # Move to the end to read new content
            logger.info(f"File pointer initialized to end for {self.filepath}")
        except FileNotFoundError:
            logger.warning(f"File not found: {self.filepath}. Will retry if it gets created.")
            self.file_object = None  # Set to None if file not found
        except Exception as e:
            logger.error(f"Error opening log file {self.filepath}: {e}")
            self.file_object = None


    def on_modified(self, event):
        """Called when a file or directory is modified."""
        if event.src_path == self.filepath and not event.is_directory:
            if not self.file_object:
                 # 如果句柄丢失，尝试重新打开
                self._initialize_file_pointer()
            self.check_for_errors()

    def on_created(self, event):
        """Called when a file or directory is created."""
        if event.src_path == self.filepath and not event.is_directory:
            # Re-initialize file pointer if the file was just created (e.g., rotated)
            logger.info(f"Detected creation of {self.filepath}. Re-initializing file pointer.")
            self._initialize_file_pointer()
            self.check_for_errors()  # Check for errors in the new file
            
    # Watchdog 默认情况下会处理 on_deleted 和 on_moved 事件，但由于我们监控的是目录，
    # 只要目标文件名不变，on_created 事件就能处理轮转后的新文件。
    # 保持 on_deleted 和 on_moved 的默认行为，依赖 _initialize_file_pointer 来处理句柄失效后的重试。

    def check_for_errors(self):
        """
        Reads new lines from the file and checks for ERROR_TAG.
        如果发现错误，检查是否包含在排除关键字中，如果不在则发送警报。
        """
        if not self.file_object:
            logger.warning(f"File object for {self.filepath} is not initialized. Skipping check.")
            return

        try:
            for line in self.file_object:
                line = line.strip()  # Remove leading/trailing whitespace
                if ERROR_TAG in line:
                    # --- 排除关键字逻辑 ---
                    should_exclude = False
                    for keyword in exclude_keywords:
                        if keyword in line:  # 检查关键字是否在错误行中
                            logger.info(
                                f"Excluded ERROR in {os.path.basename(self.filepath)} due to keyword '{keyword}': {line}")
                            should_exclude = True
                            break  # 跳出内层循环，无需检查其他排除关键字

                    if should_exclude:
                        continue  # 跳过本次报警，进入下一行日志
                    # --- 排除关键字逻辑结束 ---

                    error_string = line
                    # 读取并追加后续上下文行 (如果 show_line > 0)
                    for _ in range(show_line):
                        next_line = self.file_object.readline()
                        if next_line:
                            error_string += '\n' + next_line.strip()
                        else:
                            break  # 文件结束或无更多行

                    logger.info(f"Found ALERTABLE ERROR in {os.path.basename(self.filepath)}: {error_string}")
                    # 在消息中包含文件名，方便区分来自哪个日志
                    send_alert(f"File: {os.path.basename(self.filepath)}\n{error_string}")
        except Exception as e:
            logger.error(f"Error reading file {self.filepath}: {e}")
            # 尝试重新初始化，以防文件句柄失效
            self._initialize_file_pointer()


# --- Main Execution ---
if __name__ == "__main__":
    observer = Observer()

    # 遍历每个日志文件并为它们安排一个专用的处理程序
    for log_file_path in log_files_to_watch:
        # 确保目录存在，watchdog 监控的是目录
        log_dir = os.path.dirname(log_file_path)
        if not log_dir:  # 处理当前目录下的文件，如 "./mylog.log"
            log_dir = '.'
            logger.info(f"Monitoring file in current directory: {log_file_path}")

        # 为每个日志文件创建一个专用的处理程序
        handler = LogFileHandler(filepath=log_file_path)

        # 调度处理程序监控其父目录
        observer.schedule(handler, path=log_dir, recursive=False)
        logger.info(
            f"{prefix}: Scheduled monitoring for directory '{log_dir}' for file '{os.path.basename(log_file_path)}'")

    logger.info(f"{prefix}: Starting file system observer service...")

    try:
        observer.start()
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info(f"{prefix}: Monitoring service stopped by user.")
        observer.stop()
    except Exception as e:
        logger.critical(f"{prefix}: An unhandled error occurred: {e}", exc_info=True)
        observer.stop()  # 确保在未处理的异常发生时停止 observer
    finally:
        observer.join()  # 等待 observer 线程终止
        logger.info(f"{prefix}: Monitoring service exited.")