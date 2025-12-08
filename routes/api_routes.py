"""API 路由模块"""
import os
from flask import Blueprint, jsonify, send_file, request
from monitors.system_monitor import get_system_stats
from monitors.log_monitor import get_logs
from monitors.csv_monitor import get_csv_data
from utils.config import LOG_PATH, CSV_PATH, get_config_value, set_config_value, load_config

# 尝试导入chart_generator（可能不存在）
try:
    from utils.chart_generator import generate_csv_chart, generate_all_csv_charts
except ImportError:
    generate_csv_chart = None
    generate_all_csv_charts = None


api_bp = Blueprint('api', __name__)


@api_bp.route('/stats')
def get_stats():
    """获取当前系统资源状态"""
    return jsonify(get_system_stats())


@api_bp.route('/logs')
def get_logs_route():
    """获取日志文件内容（如果存在）"""
    result = get_logs(limit=100)
    if result is None:
        return jsonify({'error': '日志文件不存在', 'log_path': LOG_PATH})
    return jsonify(result)


@api_bp.route('/csv')
def get_csv_route():
    """获取 CSV 文件信息（如果存在）"""
    return jsonify(get_csv_data())


@api_bp.route('/download/log')
def download_log():
    """下载日志文件"""
    if not LOG_PATH or not os.path.exists(LOG_PATH):
        return jsonify({'error': '日志文件不存在'}), 404
    
    try:
        return send_file(
            LOG_PATH,
            as_attachment=True,
            download_name=os.path.basename(LOG_PATH) or 'log.txt',
            mimetype='text/plain'
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@api_bp.route('/download/csv')
def download_csv():
    """下载 CSV 文件"""
    if not CSV_PATH or not os.path.exists(CSV_PATH):
        return jsonify({'error': 'CSV 文件不存在'}), 404
    
    try:
        return send_file(
            CSV_PATH,
            as_attachment=True,
            download_name=os.path.basename(CSV_PATH) or 'data.csv',
            mimetype='text/csv'
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@api_bp.route('/csv/chart/<column_name>')
def get_csv_chart(column_name):
    """获取指定列的图表图片"""
    if generate_csv_chart is None:
        return jsonify({'error': '图表生成功能不可用'}), 501
    try:
        x_min = request.args.get('x_min', type=float)
        x_max = request.args.get('x_max', type=float)
        
        chart_img = generate_csv_chart(column_name, x_min, x_max)
        if chart_img is None:
            return jsonify({'error': f'无法生成图表: {column_name}'}), 404
        
        return jsonify({
            'column': column_name,
            'image': f'data:image/png;base64,{chart_img}',
            'x_min': x_min,
            'x_max': x_max
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@api_bp.route('/csv/charts')
def get_all_csv_charts():
    """获取所有列的图表图片"""
    if generate_all_csv_charts is None:
        return jsonify({'error': '图表生成功能不可用'}), 501
    try:
        x_min = request.args.get('x_min', type=float)
        x_max = request.args.get('x_max', type=float)
        
        charts = generate_all_csv_charts(x_min, x_max)
        if not charts:
            return jsonify({'error': '无法生成图表'}), 404
        
        # 转换为base64 data URI格式
        charts_data = {}
        for col, img_base64 in charts.items():
            charts_data[col] = f'data:image/png;base64,{img_base64}'
        
        return jsonify({
            'charts': charts_data,
            'x_min': x_min,
            'x_max': x_max
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@api_bp.route('/config', methods=['GET'])
def get_config():
    """获取当前配置"""
    config = load_config()
    return jsonify({
        'log_path': get_config_value('LOG_PATH', ''),
        'csv_path': get_config_value('CSV_PATH', ''),
        'config_file': config
    })


@api_bp.route('/config', methods=['POST'])
def set_config():
    """设置配置并立即生效"""
    try:
        data = request.get_json()
        log_path = data.get('log_path', '').strip()
        csv_path = data.get('csv_path', '').strip()
        
        # 验证路径（如果提供且不为空）
        if log_path and not os.path.exists(log_path):
            return jsonify({'error': f'日志文件不存在: {log_path}'}), 400
        
        if csv_path and not os.path.exists(csv_path):
            return jsonify({'error': f'CSV文件不存在: {csv_path}'}), 400
        
        # 保存配置
        if 'log_path' in data:
            set_config_value('LOG_PATH', log_path)
        
        if 'csv_path' in data:
            set_config_value('CSV_PATH', csv_path)
        
        # 立即重启监控线程（在后台线程中执行，避免阻塞响应）
        def restart_monitoring():
            try:
                # 使用延迟导入避免循环导入
                import sys
                if 'app' in sys.modules:
                    app_module = sys.modules['app']
                    if hasattr(app_module, 'start_log_monitoring') and 'log_path' in data:
                        app_module.start_log_monitoring()
                    if hasattr(app_module, 'start_csv_monitoring') and 'csv_path' in data:
                        app_module.start_csv_monitoring()
            except Exception:
                # 如果重启线程失败，静默处理
                pass
        
        # 在后台线程中重启监控，避免阻塞HTTP响应
        import threading
        restart_thread = threading.Thread(target=restart_monitoring, daemon=True)
        restart_thread.start()
        
        return jsonify({
            'success': True,
            'message': '配置已保存并立即生效'
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500

