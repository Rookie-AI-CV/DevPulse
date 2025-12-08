"""日志文件监控模块"""
import os
import time
from flask_socketio import SocketIO
from utils.ansi_converter import ansi_to_html
from utils.config import LOG_PATH


def log_monitoring_thread(socketio: SocketIO, stop_event=None):
    """日志监控线程，定期读取日志文件"""
    from utils.config import LOG_PATH, reload_config
    
    last_position = 0
    while True:
        # 检查停止标志
        if stop_event and stop_event.is_set():
            break
        
        # 动态重新加载配置
        reload_config()
        from utils.config import LOG_PATH
        
        if not LOG_PATH or not os.path.exists(LOG_PATH):
            time.sleep(0.5)
            continue
        
        try:
            with open(LOG_PATH, 'r', encoding='utf-8', errors='ignore') as f:
                f.seek(last_position)
                new_lines = f.readlines()
                last_position = f.tell()
                
                if new_lines:
                    # 发送新的日志行（转换 ANSI 转义序列为 HTML）
                    for line in new_lines:
                        html_line = ansi_to_html(line.rstrip())
                        socketio.emit('log_line', {'line': html_line, 'raw_line': line.rstrip()})
        except Exception as e:
            socketio.emit('log_error', {'error': str(e)})
        
        # 检查停止标志（在sleep前）
        if stop_event and stop_event.is_set():
            break
        
        time.sleep(0.5)  # 每0.5秒检查一次


def get_logs(limit=100):
    """获取日志文件内容"""
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return None
    
    try:
        with open(LOG_PATH, 'r', encoding='utf-8', errors='ignore') as f:
            lines = f.readlines()
            # 转换 ANSI 转义序列为 HTML
            html_logs = [ansi_to_html(line.rstrip()) for line in lines[-limit:]]
            return {
                'logs': html_logs,
                'log_path': LOG_PATH
            }
    except Exception as e:
        return {'error': str(e), 'log_path': LOG_PATH}

