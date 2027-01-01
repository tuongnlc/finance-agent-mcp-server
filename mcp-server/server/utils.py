import contextvars
from functools import lru_cache

from databricks.sdk import WorkspaceClient

header_store = contextvars.ContextVar("header_store")


@lru_cache(maxsize=1)
def get_workspace_client():
    """WorkspaceClient chạy dưới danh nghĩa service principal của app.

    Client được tạo một lần rồi cache lại, nên các lần gọi tool sau không phải
    authenticate lại; ``warm_up()`` gọi sẵn lúc app khởi động.
    Trên Databricks App, SDK tự đọc DATABRICKS_CLIENT_ID/DATABRICKS_CLIENT_SECRET
    do nền tảng inject; chạy local thì dùng auth mặc định của dev.
    """
    return WorkspaceClient()
