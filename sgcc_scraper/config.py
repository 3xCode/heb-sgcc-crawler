"""
SGCC ECP 招标公告爬虫 - 配置文件
"""
import os

# 基础路径
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
ANNOUNCEMENTS_DIR = os.path.join(DATA_DIR, "announcements")
FILES_DIR = os.path.join(DATA_DIR, "files")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")

# 目标网站
BASE_URL = "https://sgccetp.com.cn"
PORTAL_URL = f"{BASE_URL}/portal/"

# 列表页API
NOTE_LIST_API = f"{BASE_URL}/ecpwcmcore/index/noteList"

# 详情页API
NOTICE_BID_API = f"{BASE_URL}/ecpwcmcore/index/getNoticeBid"

# 招标公告列表页的 menuId (从URL中提取)
LIST_MENU_ID = "2018032700291334"  # 招标公告

# 爬取参数
PAGE_SIZE = 20  # 每页数量
MAX_PAGES = 15  # 最大爬取页数（约300条，覆盖约1周），设为 None 表示爬取全部
START_PAGE = 1

# 请求延迟（秒）
REQUEST_DELAY = 2

# 下载超时（秒）
DOWNLOAD_TIMEOUT = 60

# 公告类型映射
DOCTYPE_MAP = {
    "doci-bid": "招标公告",
    "doci-change": "变更公告",
    "doci-bidder": "中标公告",
}

# 项目状态映射
PRJ_STATUS_MAP = {
    1: "正在招标",
    2: "已经截止",
    3: "即将招标",
}
