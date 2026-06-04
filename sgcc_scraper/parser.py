"""
SGCC ECP 招标公告爬虫 - 文件解析模块

支持解析招投标文件：
- ZIP 压缩包（自动解压后解析内部文件，含嵌套ZIP+GBK编码修复）
- PDF 文件
- Word (.docx) 文件
- Excel (.xlsx/.xls) 文件
- 纯文本文件
- HTML 文件
"""
import os
import re
import json
import logging
import zipfile
import tempfile
import shutil
import struct
import zlib
import io
from datetime import datetime

from .utils import save_json, sanitize_filename

logger = logging.getLogger(__name__)

# 尝试导入文档解析库
try:
    import docx
    HAS_DOCX = True
except ImportError:
    HAS_DOCX = False
    logger.warning("python-docx 未安装，无法解析 .docx 文件。请运行: pip install python-docx")

try:
    import openpyxl
    HAS_XLSX = True
except ImportError:
    HAS_XLSX = False
    logger.warning("openpyxl 未安装，无法解析 .xlsx 文件。请运行: pip install openpyxl")

try:
    import xlrd
    HAS_XLS = True
except ImportError:
    HAS_XLS = False

try:
    import PyPDF2
    HAS_PDF = True
except ImportError:
    HAS_PDF = False
    logger.warning("PyPDF2 未安装，无法解析 PDF 文件。请运行: pip install PyPDF2")

try:
    from pdfminer.high_level import extract_text as pdfminer_extract
    HAS_PDFMINER = True
except ImportError:
    HAS_PDFMINER = False


class AnnouncementParser:
    """公告文件解析器"""

    def __init__(self, output_dir=None):
        from .config import OUTPUT_DIR
        self.output_dir = output_dir or os.path.join(OUTPUT_DIR, "parsed")
        os.makedirs(self.output_dir, exist_ok=True)

    def parse_file(self, file_path):
        """
        解析单个文件

        Args:
            file_path: 文件路径

        Returns:
            dict: 解析结果，包含 text, metadata 等
        """
        ext = os.path.splitext(file_path)[1].lower()

        # 如果是zip文件，先解压再解析
        if ext == ".zip":
            return self._parse_zip(file_path)

        text = ""
        if ext == ".docx":
            text = self._parse_docx(file_path)
        elif ext == ".pdf":
            text = self._parse_pdf(file_path)
        elif ext == ".xlsx":
            text = self._parse_xlsx(file_path)
        elif ext == ".xls":
            text = self._parse_xls(file_path)
        elif ext in [".txt", ".text"]:
            text = self._parse_txt(file_path)
        elif ext in [".html", ".htm"]:
            text = self._parse_html(file_path)
        else:
            logger.warning(f"不支持的文件格式: {ext}, 文件: {file_path}")
            text = f"[不支持的文件格式: {ext}]"

        if not text:
            logger.warning(f"未能从文件中提取文本: {file_path}")
            return None

        return self._build_result(file_path, ext, text)

    def _parse_zip(self, zip_path, depth=0):
        """解析ZIP压缩包（处理GBK编码 + 嵌套ZIP）"""
        if depth > 3:
            logger.warning(f"ZIP嵌套深度超过限制: {zip_path}")
            return None

        results = []
        temp_dir = tempfile.mkdtemp(prefix="sgcc_parse_")

        try:
            # 先读取整个ZIP到内存（文件都不大）
            with open(zip_path, 'rb') as f:
                raw_zip = f.read()

            # 使用内存中的ZIP进行解析
            bio = io.BytesIO(raw_zip)
            with zipfile.ZipFile(bio, 'r') as zf:
                for info in zf.infolist():
                    content = self._extract_zip_entry(raw_zip, info)
                    if content is None:
                        continue

                    # 解码文件名
                    safe_name = self._decode_zip_filename(info.filename)

                    # 跳过目录
                    if info.is_dir() or len(content) == 0:
                        continue

                    # 保存到临时目录
                    dest_path = os.path.join(temp_dir, safe_name)
                    dst_dir = os.path.dirname(dest_path)
                    if dst_dir and dst_dir != temp_dir:
                        os.makedirs(dst_dir, exist_ok=True)
                    with open(dest_path, 'wb') as f:
                        f.write(content)

            # 遍历解压后的所有文件进行文本提取
            for root, dirs, files in os.walk(temp_dir):
                for f in files:
                    fpath = os.path.join(root, f)
                    ext = os.path.splitext(f)[1].lower()

                    if ext == ".zip":
                        nested_result = self._parse_zip(fpath, depth + 1)
                        if nested_result:
                            results.append({
                                "filename": f,
                                "text": nested_result.get("full_text") or nested_result.get("text_preview", ""),
                                "text_length": nested_result.get("text_length", 0),
                                "nested": True,
                            })
                        continue

                    text = ""
                    if ext == ".docx":
                        text = self._parse_docx(fpath)
                    elif ext == ".pdf":
                        text = self._parse_pdf(fpath)
                    elif ext == ".xlsx":
                        text = self._parse_xlsx(fpath)
                    elif ext == ".xls":
                        text = self._parse_xls(fpath)
                    elif ext in [".txt", ".text"]:
                        text = self._parse_txt(fpath)
                    elif ext in [".html", ".htm"]:
                        text = self._parse_html(fpath)

                    if text:
                        results.append({
                            "filename": f,
                            "text": text,
                            "text_length": len(text),
                        })

            if not results:
                logger.warning(f"ZIP中未找到可解析的文档: {zip_path}")
                return None

            combined_text = "\n\n===== 文件分隔 =====\n\n".join(
                [f"--- {r['filename']} ---\n{r['text']}" for r in results]
            )

            return self._build_result(zip_path, ".zip", combined_text,
                                      extra={"internal_files": [r['filename'] for r in results]})

        except Exception as e:
            logger.error(f"解析ZIP失败 ({zip_path}): {e}")
            return None
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def _extract_zip_entry(self, raw_zip, info):
        """从ZIP原始字节中提取单个文件内容（绕过编码问题）"""
        try:
            # 方法1: 直接尝试用zipfile模块读取
            return info._open_to_read()  # 这个可能还是失败...
        except Exception:
            pass

        try:
            # 方法2: 手动从原始字节中提取
            off = info.header_offset
            name_len = struct.unpack_from('<H', raw_zip, off + 26)[0]
            extra_len = struct.unpack_from('<H', raw_zip, off + 28)[0]
            data_start = off + 30 + name_len + extra_len

            if info.compress_size <= 0:
                return b''

            compressed = raw_zip[data_start:data_start + info.compress_size]

            if info.compress_type == 0:  # stored
                return compressed
            elif info.compress_type == 8:  # deflated
                return zlib.decompress(compressed, -15)
            else:
                logger.debug(f"不支持的压缩类型: {info.compress_type}")
                return None
        except Exception as e:
            logger.debug(f"手动提取ZIP条目失败: {e}")
            return None

    def _decode_zip_filename(self, raw_name):
        """解码ZIP文件名（处理GBK/CP437编码）"""
        try:
            decoded = raw_name.encode('cp437').decode('gbk')
        except (UnicodeEncodeError, UnicodeDecodeError):
            try:
                decoded = raw_name.encode('cp437').decode('gb18030')
            except (UnicodeEncodeError, UnicodeDecodeError):
                decoded = raw_name

        # 清理路径分隔符
        decoded = decoded.replace('\\', '/')
        # 取最后的文件名部分（去掉目录前缀）
        parts = decoded.split('/')
        decoded = '/'.join(p for p in parts if p)

        safe = sanitize_filename(decoded)
        if not safe or safe.isspace() or safe in ('.', '..'):
            safe = f"file_{abs(hash(raw_name)) % 100000}"
        return safe

    def _build_result(self, file_path, ext, text, extra=None):
        """构建解析结果"""
        # 使用提取的文本进行解读
        analysis = self._analyze_announcement(text)

        result = {
            "file_path": file_path,
            "filename": os.path.basename(file_path),
            "file_type": ext,
            "text_preview": text[:500],      # 短预览（用于列表展示）
            "full_text": text,               # 完整文本
            "text_length": len(text),
            "analysis": analysis,
            "parse_time": datetime.now().isoformat(),
        }

        if extra:
            result.update(extra)

        return result

    def _parse_docx(self, file_path):
        """解析 Word 文档"""
        if not HAS_DOCX:
            logger.error("python-docx 未安装")
            return ""
        try:
            doc = docx.Document(file_path)
            paragraphs = []
            for para in doc.paragraphs:
                if para.text.strip():
                    paragraphs.append(para.text.strip())

            # 也解析表格
            for table in doc.tables:
                for row in table.rows:
                    row_text = []
                    for cell in row.cells:
                        if cell.text.strip():
                            row_text.append(cell.text.strip())
                    if row_text:
                        paragraphs.append(" | ".join(row_text))

            return "\n".join(paragraphs)
        except Exception as e:
            logger.error(f"解析 docx 文件失败: {e}")
            return ""

    def _parse_pdf(self, file_path):
        """解析 PDF 文件"""
        text = ""
        # 优先使用 pdfminer（对中文支持更好）
        if HAS_PDFMINER:
            try:
                text = pdfminer_extract(file_path)
                if text.strip():
                    return text.strip()
            except Exception as e:
                logger.debug(f"pdfminer 解析失败: {e}")

        # 备用 PyPDF2
        if HAS_PDF:
            try:
                with open(file_path, "rb") as f:
                    reader = PyPDF2.PdfReader(f)
                    pages = []
                    for page in reader.pages:
                        page_text = page.extract_text()
                        if page_text:
                            pages.append(page_text)
                    text = "\n".join(pages)
            except Exception as e:
                logger.error(f"PyPDF2 解析失败: {e}")

        return text.strip()

    def _parse_txt(self, file_path):
        """解析文本文件"""
        encodings = ["utf-8", "gbk", "gb2312", "gb18030", "latin-1"]
        for enc in encodings:
            try:
                with open(file_path, "r", encoding=enc) as f:
                    return f.read()
            except (UnicodeDecodeError, UnicodeError):
                continue
        return ""

    def _parse_html(self, file_path):
        """解析 HTML 文件"""
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                html = f.read()
            # 简单的HTML标签移除
            text = re.sub(r"<style[^>]*>.*?</style>", "", html, flags=re.DOTALL)
            text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
            text = re.sub(r"<[^>]+>", " ", text)
            text = re.sub(r"\s+", " ", text)
            return text.strip()
        except Exception as e:
            logger.error(f"解析 HTML 失败: {e}")
            return ""

    def _parse_xlsx(self, file_path):
        """解析 Excel (.xlsx) 文件"""
        if not HAS_XLSX:
            logger.error("openpyxl 未安装")
            return ""
        try:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            all_text = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                sheet_lines = [f"--- Sheet: {sheet_name} ---"]
                for row in ws.iter_rows(values_only=True):
                    row_vals = [str(c) if c is not None else "" for c in row]
                    row_text = " | ".join(row_vals).strip()
                    if row_text and not all(v == "" for v in row_vals):
                        sheet_lines.append(row_text)
                all_text.append("\n".join(sheet_lines))
            wb.close()
            return "\n\n".join(all_text)
        except Exception as e:
            logger.error(f"解析 xlsx 文件失败: {e}")
            return ""

    def _parse_xls(self, file_path):
        """解析 Excel (.xls) 文件"""
        if not HAS_XLS:
            logger.debug("xlrd 未安装，尝试用 openpyxl")
            return self._parse_xlsx(file_path)
        try:
            wb = xlrd.open_workbook(file_path)
            all_text = []
            for sheet in wb.sheets():
                sheet_lines = [f"--- Sheet: {sheet.name} ---"]
                for row_idx in range(sheet.nrows):
                    row_vals = [str(sheet.cell_value(row_idx, col_idx)) for col_idx in range(sheet.ncols)]
                    row_text = " | ".join(row_vals).strip()
                    if row_text:
                        sheet_lines.append(row_text)
                all_text.append("\n".join(sheet_lines))
            return "\n\n".join(all_text)
        except Exception as e:
            logger.error(f"解析 xls 文件失败: {e}")
            return ""

    # ---- HTML渲染（用于Web预览） ----

    def _extract_and_render_all(self, file_path):
        """提取并渲染ZIP内所有文件为HTML（供Web预览用）"""
        ext = os.path.splitext(file_path)[1].lower()

        if ext == ".zip":
            return self._extract_zip_and_render(file_path)
        else:
            html = self.render_to_html(file_path)
            name = os.path.basename(file_path)
            return [{"name": name, "html": html}]

    def _extract_zip_and_render(self, zip_path, depth=0):
        """解压ZIP并渲染所有内部文件"""
        if depth > 3:
            return [{"name": "error", "html": "<p>ZIP嵌套过深</p>"}]

        results = []
        try:
            with open(zip_path, 'rb') as f:
                raw_zip = f.read()

            bio = io.BytesIO(raw_zip)
            with zipfile.ZipFile(bio, 'r') as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue

                    content = self._extract_zip_entry(raw_zip, info)
                    if content is None or len(content) == 0:
                        continue

                    # 解码文件名
                    safe_name = self._decode_zip_filename(info.filename)

                    # 判断文件类型
                    ext = os.path.splitext(safe_name)[1].lower()

                    if ext == ".zip":
                        # 嵌套ZIP：写临时文件递归处理
                        tmp = tempfile.NamedTemporaryFile(suffix='.zip', delete=False)
                        tmp.write(content)
                        tmp.close()
                        nested = self._extract_zip_and_render(tmp.name, depth + 1)
                        os.unlink(tmp.name)
                        results.extend(nested)
                    elif ext in (".xlsx", ".xls"):
                        tmp = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
                        tmp.write(content)
                        tmp.close()
                        html = self._render_xlsx_html(tmp.name) if ext == ".xlsx" else self._render_xls_html(tmp.name)
                        os.unlink(tmp.name)
                        results.append({"name": safe_name, "html": html})
                    elif ext == ".docx":
                        tmp = tempfile.NamedTemporaryFile(suffix='.docx', delete=False)
                        tmp.write(content)
                        tmp.close()
                        html = self._render_docx_html(tmp.name)
                        os.unlink(tmp.name)
                        results.append({"name": safe_name, "html": html})
                    elif ext == ".pdf":
                        tmp = tempfile.NamedTemporaryFile(suffix='.pdf', delete=False)
                        tmp.write(content)
                        tmp.close()
                        text = self._parse_pdf(tmp.name)
                        os.unlink(tmp.name)
                        html = f'<pre style="white-space:pre-wrap;font-family:inherit;line-height:1.8">{self._escape_html(text)}</pre>'
                        results.append({"name": safe_name, "html": html})
                    elif ext in (".txt", ".text"):
                        try:
                            text = content.decode('gbk')
                        except:
                            text = content.decode('utf-8', errors='replace')
                        html = f'<pre style="white-space:pre-wrap;font-family:inherit;line-height:1.8">{self._escape_html(text)}</pre>'
                        results.append({"name": safe_name, "html": html})

            return results
        except Exception as e:
            logger.error(f"提取渲染ZIP失败: {e}")
            return [{"name": "error", "html": f'<p style="color:red">解析失败: {self._escape_html(str(e))}</p>'}]

    def render_to_html(self, file_path):
        """将文件渲染为HTML格式（用于Web预览）"""
        ext = os.path.splitext(file_path)[1].lower()
        if ext == ".xlsx":
            return self._render_xlsx_html(file_path)
        elif ext == ".xls":
            return self._render_xls_html(file_path)
        elif ext == ".docx":
            return self._render_docx_html(file_path)
        else:
            text = self.parse_file(file_path)
            if text:
                full = text.get("full_text") or text.get("text_preview", "")
                return f'<pre style="white-space:pre-wrap;font-family:inherit">{self._escape_html(full)}</pre>'
            return '<p style="color:#999">无法解析此文件</p>'

    def _render_xlsx_html(self, file_path):
        """将Excel渲染为HTML表格"""
        if not HAS_XLSX:
            return '<p style="color:#999">openpyxl未安装</p>'
        try:
            wb = openpyxl.load_workbook(file_path, data_only=True)
            html_parts = []

            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                html_parts.append(f'<h3 style="margin:16px 0 8px;color:#1a73e8">📊 {self._escape_html(sheet_name)}</h3>')

                # 获取合并单元格信息
                merged = set()
                for mg in ws.merged_cells.ranges:
                    for row in range(mg.min_row, mg.max_row + 1):
                        for col in range(mg.min_col, mg.max_col + 1):
                            merged.add((row, col))

                # 找出有效行列范围
                rows = list(ws.iter_rows(values_only=True))
                if not rows:
                    continue

                max_col = max(len(row) for row in rows) if rows else 0
                if max_col == 0:
                    continue

                html_parts.append('<div style="overflow-x:auto;margin-bottom:24px">')
                html_parts.append('<table style="border-collapse:collapse;width:100%;font-size:13px">')

                for r_idx, row in enumerate(rows):
                    html_parts.append('<tr>')
                    for c_idx in range(max_col):
                        val = row[c_idx] if c_idx < len(row) else ""
                        cell_text = str(val) if val is not None else ""

                        # 跳过完全空行
                        style = ""
                        if (r_idx + 1, c_idx + 1) in merged:
                            style = "background:#f0f7ff;"

                        # 第一行作为表头
                        if r_idx == 0:
                            html_parts.append(
                                f'<th style="border:1px solid #dadce0;padding:6px 10px;background:#f8f9fa;'
                                f'text-align:left;font-weight:600;white-space:nowrap;{style}">'
                                f'{self._escape_html(cell_text)}</th>'
                            )
                        else:
                            html_parts.append(
                                f'<td style="border:1px solid #e8eaed;padding:6px 10px;{style}">'
                                f'{self._escape_html(cell_text)}</td>'
                            )
                    html_parts.append('</tr>')
                html_parts.append('</table></div>')

            wb.close()
            return '\n'.join(html_parts)
        except Exception as e:
            logger.error(f"渲染xlsx HTML失败: {e}")
            return f'<p style="color:red">渲染失败: {self._escape_html(str(e))}</p>'

    def _render_xls_html(self, file_path):
        """将旧版Excel渲染为HTML表格"""
        if not HAS_XLS:
            return self._render_xlsx_html(file_path)
        try:
            wb = xlrd.open_workbook(file_path)
            html_parts = []
            for sheet in wb.sheets():
                html_parts.append(f'<h3 style="margin:16px 0 8px;color:#1a73e8">📊 {self._escape_html(sheet.name)}</h3>')
                html_parts.append('<div style="overflow-x:auto;margin-bottom:24px">')
                html_parts.append('<table style="border-collapse:collapse;width:100%;font-size:13px">')
                for r_idx in range(sheet.nrows):
                    html_parts.append('<tr>')
                    for c_idx in range(sheet.ncols):
                        val = sheet.cell_value(r_idx, c_idx)
                        cell_text = str(val) if val else ""
                        if r_idx == 0:
                            html_parts.append(
                                f'<th style="border:1px solid #dadce0;padding:6px 10px;background:#f8f9fa;'
                                f'text-align:left;font-weight:600">{self._escape_html(cell_text)}</th>'
                            )
                        else:
                            html_parts.append(
                                f'<td style="border:1px solid #e8eaed;padding:6px 10px">{self._escape_html(cell_text)}</td>'
                            )
                    html_parts.append('</tr>')
                html_parts.append('</table></div>')
            return '\n'.join(html_parts)
        except Exception as e:
            return f'<p style="color:red">渲染失败: {self._escape_html(str(e))}</p>'

    def _render_docx_html(self, file_path):
        """将Word文档渲染为格式化HTML"""
        if not HAS_DOCX:
            return '<p style="color:#999">python-docx未安装</p>'
        try:
            doc = docx.Document(file_path)
            html_parts = []

            for para in doc.paragraphs:
                text = para.text.strip()
                if not text:
                    html_parts.append('<br>')
                    continue

                # 根据样式判断格式
                style_name = para.style.name if para.style else ""
                if 'Heading 1' in style_name or 'heading 1' in style_name:
                    html_parts.append(f'<h2 style="margin:16px 0 8px;color:#1a73e8;border-bottom:2px solid #1a73e8;padding-bottom:6px">{self._escape_html(text)}</h2>')
                elif 'Heading 2' in style_name or 'heading 2' in style_name:
                    html_parts.append(f'<h3 style="margin:12px 0 6px;color:#1557b0">{self._escape_html(text)}</h3>')
                elif 'Heading' in style_name:
                    html_parts.append(f'<h4 style="margin:10px 0 4px;color:#333">{self._escape_html(text)}</h4>')
                else:
                    # 检查是否为列表项
                    if text.startswith(('（', '(', '第', '一','二','三','四','五','六','七','八','九','十')) or text[0].isdigit():
                        html_parts.append(f'<p style="margin:4px 0;padding-left:16px;text-indent:-16px;line-height:1.8">{self._escape_html(text)}</p>')
                    else:
                        html_parts.append(f'<p style="margin:6px 0;line-height:1.8;text-indent:2em">{self._escape_html(text)}</p>')

            # 解析表格
            for table in doc.tables:
                html_parts.append('<div style="overflow-x:auto;margin:12px 0">')
                html_parts.append('<table style="border-collapse:collapse;width:100%;font-size:13px">')
                for r_idx, row in enumerate(table.rows):
                    html_parts.append('<tr>')
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        tag = 'th' if r_idx == 0 else 'td'
                        style = 'border:1px solid #dadce0;padding:6px 10px;' + ('background:#f8f9fa;font-weight:600' if r_idx == 0 else '')
                        html_parts.append(f'<{tag} style="{style}">{self._escape_html(cell_text)}</{tag}>')
                    html_parts.append('</tr>')
                html_parts.append('</table></div>')

            return '\n'.join(html_parts)
        except Exception as e:
            logger.error(f"渲染docx HTML失败: {e}")
            return f'<p style="color:red">渲染失败: {self._escape_html(str(e))}</p>'

    @staticmethod
    def _escape_html(text):
        """转义HTML特殊字符"""
        return str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')

    # ---- 公告分析 ----
        """
        解读招标公告内容，提取关键信息

        Args:
            text: 公告文本内容

        Returns:
            dict: 结构化的分析结果
        """
        analysis = {
            "项目名称": self._extract(text, r"(?:项目名称|采购项目名称)[：:]\s*(.+)"),
            "项目编号": self._extract(text, r"(?:项目编号|采购项目编号|招标编号)[：:]\s*([A-Za-z0-9\-_]+)"),
            "招标人": self._extract(text, r"(?:招标人|采购人|招标单位)[：:]\s*(.+)"),
            "招标代理机构": self._extract(text, r"(?:招标代理机构|采购代理机构)[：:]\s*(.+)"),
            "联系方式": self._extract(text, r"(?:联系电话|电话|联系方式)[：:]\s*([\d\-+()（）\s]+)"),
            "邮箱": self._extract(text, r"(?:邮箱|电子邮箱|E[- ]?mail)[：:]\s*([\w@.]+)"),
            "开标时间": self._extract(text, r"(?:开标时间|截标时间|投标截止时间)[：:]\s*(.+)"),
            "开标地点": self._extract(text, r"(?:开标地点|开标地址)[：:]\s*(.+)"),
            "招标文件获取截止时间": self._extract(text, r"(?:招标文件获取截止时间|标书发售截止时间|获取截止时间)[：:]\s*(.+)"),
            "采购类型": self._extract(text, r"(?:采购类型|招标类型)[：:]\s*(.+)"),
            "预算金额": self._extract(text, r"(?:预算金额|最高限价|采购预算)[：:]\s*(.+)"),
            "投标保证金": self._extract(text, r"(?:投标保证金|保证金)[：:]\s*(.+)"),
            "是否接受联合体": self._extract(text, r"(?:是否接受联合体|联合体投标)[：:]\s*(.+)"),
            "资质要求": self._extract_section(text, r"资质[要条]求|投标人资格[要条]求|供应商资格[要条]求"),
            "采购范围": self._extract_section(text, r"采购范围|招标范围|项目概况"),
            "标段划分": self._extract_section(text, r"标[段包]划[分设]|分[标段包]"),
        }

        # 提取时间节点
        time_points = self._extract_time_points(text)
        if time_points:
            analysis["关键时间节点"] = time_points

        # 提取招标货物/服务清单关键词
        keywords = self._extract_keywords(text)
        if keywords:
            analysis["关键货物/服务"] = keywords

        # 生成摘要
        analysis["摘要"] = self._generate_summary(text, analysis)

        return analysis

    def _extract(self, text, pattern):
        """正则提取单个字段"""
        match = re.search(pattern, text)
        if match:
            value = match.group(1).strip()
            # 限制长度
            if len(value) > 200:
                value = value[:200] + "..."
            return value
        return None

    def _extract_section(self, text, section_pattern):
        """提取某个章节的内容"""
        # 找到章节标题位置
        match = re.search(section_pattern, text, re.IGNORECASE)
        if not match:
            return None

        start = match.end()
        # 取后面500个字符
        section_text = text[start:start + 500].strip()
        # 尝试在下一个标题处截断
        next_section = re.search(
            r"\n\s*(?:[一二三四五六七八九十]|\d+[\.、）]|[（(]\w+[）)])",
            section_text,
        )
        if next_section:
            section_text = section_text[: next_section.start()]

        if len(section_text) > 300:
            section_text = section_text[:300] + "..."

        return section_text.strip() or None

    def _extract_time_points(self, text):
        """提取关键时间节点"""
        time_patterns = [
            (r"招标文件.*?(?:获取|发售|开始).*?(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?\s*\d{1,2}:\d{2}(?::\d{2})?)", "招标文件获取开始"),
            (r"招标文件.*?(?:截止|结束).*?(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?\s*\d{1,2}:\d{2}(?::\d{2})?)", "招标文件获取截止"),
            (r"(?:开标时间|投标截止).*?(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?\s*\d{1,2}:\d{2}(?::\d{2})?)", "开标/截标时间"),
            (r"(?:澄清|答疑).*?(?:截止).*?(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?\s*\d{1,2}:\d{2}(?::\d{2})?)", "澄清截止时间"),
        ]

        results = {}
        for pattern, label in time_patterns:
            match = re.search(pattern, text)
            if match:
                results[label] = match.group(1).strip()

        return results if results else None

    def _extract_keywords(self, text):
        """提取招标相关的关键货物/服务关键词"""
        # 常见的电力设备和服务关键词
        device_keywords = [
            "变压器", "开关柜", "电缆", "导线", "绝缘子", "避雷器", "断路器",
            "互感器", "电抗器", "电容器", "GIS", "环网柜", "箱变", "配电箱",
            "电能表", "采集终端", "集中器", "专变终端", "通信单元",
            "铁塔", "钢管杆", "水泥杆", "金具", "光缆", "OPGW",
            "监控系统", "保护装置", "测控装置", "自动化系统",
            "充电桩", "储能", "光伏", "风电", "逆变器",
            "施工", "监理", "设计", "咨询", "运维", "检修", "调试",
            "软件", "平台", "系统集成", "大数据", "人工智能", "数字化",
        ]

        found = []
        text_lower = text.lower()
        for kw in device_keywords:
            if kw.lower() in text_lower:
                found.append(kw)

        return list(set(found))[:20] if found else None  # 最多20个

    def _generate_summary(self, text, analysis):
        """生成公告摘要"""
        parts = []

        if analysis.get("项目名称"):
            parts.append(f"项目名称: {analysis['项目名称']}")
        if analysis.get("项目编号"):
            parts.append(f"编号: {analysis['项目编号']}")
        if analysis.get("招标人"):
            parts.append(f"招标人: {analysis['招标人']}")
        if analysis.get("采购类型"):
            parts.append(f"类型: {analysis['采购类型']}")
        if analysis.get("开标时间"):
            parts.append(f"开标时间: {analysis['开标时间']}")

        keywords = analysis.get("关键货物/服务")
        if keywords:
            parts.append(f"涉及: {', '.join(keywords[:5])}")

        if analysis.get("是否接受联合体"):
            parts.append(f"联合体: {analysis['是否接受联合体']}")

        return "；".join(parts) if parts else "未能自动生成摘要"

    def batch_parse(self, file_dir):
        """
        批量解析目录下的所有文件

        Args:
            file_dir: 文件目录

        Returns:
            list: 解析结果列表
        """
        results = []
        for root, dirs, files in os.walk(file_dir):
            for f in files:
                file_path = os.path.join(root, f)
                logger.info(f"解析文件: {file_path}")
                result = self.parse_file(file_path)
                if result:
                    results.append(result)

        # 保存解析结果
        save_json(results, os.path.join(self.output_dir, "parsed_results.json"))

        # 生成汇总报告
        self._generate_report(results)

        return results

    def _generate_report(self, results):
        """生成解读报告"""
        report_lines = []
        report_lines.append("=" * 70)
        report_lines.append("招标公告解读报告")
        report_lines.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        report_lines.append(f"共解析 {len(results)} 份文件")
        report_lines.append("=" * 70)
        report_lines.append("")

        for i, result in enumerate(results, 1):
            analysis = result.get("analysis", {})
            report_lines.append(f"--- {i}. {os.path.basename(result['file_path'])} ---")
            report_lines.append(f"来源文件: {result['filename']}")
            report_lines.append(f"文件类型: {result['file_type']}")
            report_lines.append(f"文本长度: {result['text_length']} 字符")
            report_lines.append("")

            if analysis:
                report_lines.append(f"【摘要】{analysis.get('摘要', 'N/A')}")
                report_lines.append("")

                # 基本信息
                for key in ["项目名称", "项目编号", "招标人", "招标代理机构",
                           "联系方式", "邮箱", "采购类型", "预算金额",
                           "是否接受联合体"]:
                    val = analysis.get(key)
                    if val:
                        report_lines.append(f"  {key}: {val}")

                # 时间节点
                time_points = analysis.get("关键时间节点")
                if time_points:
                    report_lines.append("")
                    report_lines.append("  【关键时间节点】")
                    for k, v in time_points.items():
                        report_lines.append(f"    {k}: {v}")

                # 关键货物/服务
                keywords = analysis.get("关键货物/服务")
                if keywords:
                    report_lines.append("")
                    report_lines.append(f"  【涉及货物/服务】{', '.join(keywords)}")

                # 资质要求
                zizhi = analysis.get("资质要求")
                if zizhi:
                    report_lines.append("")
                    report_lines.append(f"  【资质要求】{zizhi}")

                # 采购范围
                scope = analysis.get("采购范围")
                if scope:
                    report_lines.append("")
                    report_lines.append(f"  【采购范围】{scope}")

            report_lines.append("")
            report_lines.append("")

        report_text = "\n".join(report_lines)

        # 保存报告
        report_path = os.path.join(self.output_dir, "analysis_report.txt")
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report_text)

        logger.info(f"解读报告已保存: {report_path}")
        return report_path
