.PHONY: install backend frontend verify-scenario

install:
	cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
	cd frontend && npm ci

backend:
	cd backend && ./run.sh

frontend:
	cd frontend && npm run dev

# 隔离临时库一键验收 HH-721 转站 + SH-824 交班场景（65 项断言）
verify-scenario:
	bash scripts/run_verification.sh
