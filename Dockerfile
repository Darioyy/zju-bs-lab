FROM python:3.12-slim

WORKDIR /srv

# 装依赖用的 PyPI 源。默认是官方源；国内服务器上构建时换成国内镜像，见 deploy/.env.example
ARG PIP_INDEX_URL=https://pypi.org/simple

# 先只拷依赖清单再安装，代码改了重新构建时这一层能用缓存
COPY requirements.txt .
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" -r requirements.txt

COPY app app
COPY static static

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
