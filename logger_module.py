import os
import logging
from logging.handlers import TimedRotatingFileHandler


class LoggerManager:
    _loggers = {}  # 存储不同路径对应的 Logger 实例

    @classmethod
    def get_logger(cls, log_dir="logs", log_name="app.log"):
        """
        获取指定路径的日志 Logger 实例。
        :param log_dir: 日志存储目录
        :param log_name: 日志文件名
        :return: Logger 实例
        """
        # 生成唯一的 key，用于区分不同的日志路径
        logger_key = f"{log_dir}/{log_name}"

        if logger_key not in cls._loggers:
            # 创建日志目录
            if not os.path.exists(log_dir):
                os.makedirs(log_dir)

            # 定义日志文件路径
            log_file = os.path.join(log_dir, log_name)

            # 创建 Logger
            logger = logging.getLogger(logger_key)
            logger.setLevel(logging.DEBUG)

            # 检查是否已经有处理器
            if not logger.handlers:
                # 创建按天滚动的日志处理器
                handler = TimedRotatingFileHandler(
                    log_file,
                    when="midnight",  # 每天午夜滚动
                    interval=1,       # 每隔 1 天滚动一次
                    backupCount=7,    # 保留最近 7 天的日志文件
                    encoding="utf-8"
                )
                handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
                logger.addHandler(handler)

                # 控制台处理器
                console_handler = logging.StreamHandler()
                console_handler.setLevel(logging.DEBUG)  # 设置控制台日志级别
                console_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
                logger.addHandler(console_handler)

            # 将 Logger 实例缓存起来
            cls._loggers[logger_key] = logger

        return cls._loggers[logger_key]
