# Inventory Investigator MCP server - build from the repo root:
#   docker build -t inventory-investigator-mcp .
#   docker run -p 8000:8000 -e INV_API_KEY=change-me inventory-investigator-mcp
FROM python:3.12-slim
WORKDIR /app
COPY mcp-server/pyproject.toml mcp-server/
COPY mcp-server/src mcp-server/src
RUN pip install --no-cache-dir ./mcp-server
# The answer key (eval_cases.csv) is excluded in .dockerignore: the agent must never see it.
COPY data /app/data
ENV INV_DATA_DIR=/app/data HOST=0.0.0.0 PORT=8000 PYTHONUNBUFFERED=1
EXPOSE 8000
RUN useradd --create-home --uid 10001 app
USER app
CMD ["inventory-mcp"]
