"""配置管理模块"""
import os
import json

# 配置文件路径
CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config.json')


def load_config():
    """从配置文件加载配置"""
    config = {}
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
        except Exception:
            pass
    return config


def save_config(config):
    """保存配置到文件"""
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        return True
    except Exception:
        return False


def get_config_value(key, default=''):
    """获取配置值，优先使用环境变量，其次使用配置文件"""
    # 优先使用环境变量
    env_value = os.getenv(key, '')
    if env_value:
        return env_value
    
    # 其次使用配置文件
    config = load_config()
    return config.get(key, default)


def set_config_value(key, value):
    """设置配置值到配置文件"""
    config = load_config()
    config[key] = value
    return save_config(config)


# 日志文件路径（优先环境变量，其次配置文件，最后默认值）
LOG_PATH = get_config_value('LOG_PATH', '/root/job.log')

# CSV 文件路径（优先环境变量，其次配置文件，最后默认值）
CSV_PATH = get_config_value('CSV_PATH', '/root/autodl-tmp/output/results.csv')


def reload_config():
    """重新加载配置（用于动态更新）"""
    global LOG_PATH, CSV_PATH
    LOG_PATH = get_config_value('LOG_PATH', '/root/job.log')
    CSV_PATH = get_config_value('CSV_PATH', '/root/autodl-tmp/output/results.csv')

# BATCH_SIZE 环境变量（用于X轴）
BATCH_SIZE = os.getenv('BATCH_SIZE', '1')
try:
    BATCH_SIZE_VALUE = float(BATCH_SIZE)
except (ValueError, TypeError):
    BATCH_SIZE_VALUE = 1.0

# X轴名称环境变量（默认是epoch）
X_AXIS_NAME = os.getenv('X_AXIS_NAME', 'epoch')

