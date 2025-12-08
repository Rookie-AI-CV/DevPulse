"""ANSI 转义序列转换为 HTML 的工具函数"""
import re


def ansi_to_html(text):
    """将 ANSI 转义序列转换为 HTML"""
    if not text:
        return ''
    
    # ANSI 转义序列的正则表达式
    # 匹配标准格式：\x1b[CODEm, \033[CODEm, \u001b[CODEm
    # 也匹配简化格式：[CODEm（如果转义字符丢失）
    ansi_escape = re.compile(r'(?:\x1b|\033|\u001b)\[([0-9;]+)m|\[([0-9;]+)m')
    
    # ANSI 颜色代码到 HTML 颜色的映射
    color_map = {
        '30': '#000000',  # 黑色
        '31': '#ff5555',  # 红色
        '32': '#50fa7b',  # 绿色
        '33': '#f1fa8c',  # 黄色
        '34': '#bd93f9',  # 蓝色
        '35': '#ff79c6',  # 紫色
        '36': '#8be9fd',  # 青色
        '37': '#f8f8f2',  # 白色
        '90': '#6272a4',  # 亮黑色
        '91': '#ff6e6e',  # 亮红色
        '92': '#69ff94',  # 亮绿色
        '93': '#ffffa5',  # 亮黄色
        '94': '#d6acff',  # 亮蓝色
        '95': '#ff92d0',  # 亮紫色
        '96': '#a4ffff',  # 亮青色
        '97': '#ffffff',  # 亮白色
    }
    
    # 转义 HTML 特殊字符
    html_text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    
    # 处理 ANSI 转义序列
    result = []
    last_pos = 0
    current_styles = []
    
    for match in ansi_escape.finditer(html_text):
        # 添加转义序列之前的文本
        if match.start() > last_pos:
            text_before = html_text[last_pos:match.start()]
            if text_before:
                if current_styles:
                    result.append(f'<span style="{"; ".join(current_styles)}">{text_before}</span>')
                else:
                    result.append(text_before)
        
        # 处理 ANSI 代码（从第一个或第二个捕获组获取代码）
        # 优先使用第一个捕获组（标准格式），如果没有则使用第二个捕获组（简化格式）
        codes_str = match.group(1) if match.group(1) else (match.group(2) if match.lastindex and match.lastindex >= 2 else '')
        codes = codes_str.split(';') if codes_str else []
        
        # 重置所有样式
        if '0' in codes or not codes:
            current_styles = []
        else:
            for code in codes:
                code = code.strip()
                if not code:
                    continue
                
                # 颜色代码
                if code in color_map:
                    # 移除之前的颜色样式
                    current_styles = [s for s in current_styles if not s.startswith('color:')]
                    current_styles.append(f'color: {color_map[code]}')
                # 粗体
                elif code == '1':
                    if 'font-weight: bold' not in current_styles:
                        current_styles.append('font-weight: bold')
                # 暗淡
                elif code == '2':
                    current_styles.append('opacity: 0.5')
                # 斜体
                elif code == '3':
                    if 'font-style: italic' not in current_styles:
                        current_styles.append('font-style: italic')
                # 下划线
                elif code == '4':
                    if 'text-decoration: underline' not in current_styles:
                        current_styles.append('text-decoration: underline')
                # 重置
                elif code == '0':
                    current_styles = []
        
        last_pos = match.end()
    
    # 添加剩余的文本
    if last_pos < len(html_text):
        text_after = html_text[last_pos:]
        if text_after:
            if current_styles:
                result.append(f'<span style="{"; ".join(current_styles)}">{text_after}</span>')
            else:
                result.append(text_after)
    
    return ''.join(result) if result else html_text

