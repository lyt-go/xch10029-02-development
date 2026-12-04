"""业务路由汇总：通用资源路由按模块 key 分派到独立业务服务。

分户到达交班台是带跨集合业务规则的专用路由，必须排在通用 /{module} 路由之前注册，
避免其路径片段被动态资源路由抢先匹配。
"""
from __future__ import annotations

from app.routers import relocation_desk, resource

ROUTERS = [relocation_desk, resource]
