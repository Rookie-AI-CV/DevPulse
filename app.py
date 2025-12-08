"""DevPulse 主应用文件"""
import threading
from flask import Flask, render_template
from flask_socketio import SocketIO

from utils.config import LOG_PATH, CSV_PATH
from monitors.system_monitor import monitoring_thread
from monitors.log_monitor import log_monitoring_thread
from monitors.csv_monitor import csv_monitoring_thread
from routes.api_routes import api_bp
from routes.websocket_routes import register_websocket_handlers

# 创建 Flask 应用
app = Flask(__name__)
app.config['SECRET_KEY'] = 'devpulse-secret-key'
socketio = SocketIO(app, cors_allowed_origins="*")

# 注册蓝图
app.register_blueprint(api_bp, url_prefix='/api')

# 注册 WebSocket 处理器
register_websocket_handlers(socketio)


@app.route('/')
def index():
    """主页面"""
    return render_template('index.html')


if __name__ == '__main__':
    # 启动监控线程
    monitoring_thread_obj = threading.Thread(target=monitoring_thread, args=(socketio,), daemon=True)
    monitoring_thread_obj.start()
    
    # 启动日志监控线程
    if LOG_PATH:
        log_thread_obj = threading.Thread(target=log_monitoring_thread, args=(socketio,), daemon=True)
        log_thread_obj.start()
    
    # 启动 CSV 监控线程
    if CSV_PATH:
        csv_thread_obj = threading.Thread(target=csv_monitoring_thread, args=(socketio,), daemon=True)
        csv_thread_obj.start()
    
    # 启动 Flask 应用
    # 使用 eventlet 作为服务器（已在 requirements.txt 中安装）
    socketio.run(app, host='0.0.0.0', port=6008, debug=True, allow_unsafe_werkzeug=True)
