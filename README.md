# 阅标 · 招标雷达与投标复核

[English](README.en.md)

投标时，最怕把补遗前的清单拿去报价，或者在几百页文件中漏掉一句否决条款。阅标把选标、读标、查差异和整理交付物串在一起，每条自动提取的判断都能回原文复核。

| 环节 | 怎么用 |
| --- | --- |
| 投标雷达 | 按地区、专业和时间等筛选公告，记录关注、证书有效期和是否跟进。 |
| 读标 | 从 PDF 中提取截止时间、资格、评分和否决条款，沿证据回到原页，冲突项交给人核对。 |
| 工程复核 | 比对补遗、新旧清单和技术响应，从差异回到工作表与单元格。 |
| 通用采购 | 对照资质、评分依据和分项报价，整理响应矩阵及 Word、Excel 文件。 |

## 从虚构标段开始

在 Windows 上用 Python 3.11 或 3.12 运行。建议使用纯英文安装路径。若 Python 包和临时目录路径都含非 ASCII 字符，Docling 可能回退到 pdfplumber。可将当前终端的 TEMP 和 TMP 指向可写的纯英文路径后启动。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --workbench --port 8767
```

打开 <http://127.0.0.1:8767/review.html>，选工程版，在使用说明里载入模拟资料，检查桥架数量变化和补遗依据。通用版可以试校园网络运维样本。直接运行 `run.py` 可进入单文件模式。

PDF 在本机解析，检索公告时可能联网。请勿对外开放服务端口。核对原文、最新补遗和提交版本后再使用导出结果。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

界面使用 [GSAP](https://gsap.com/standard-license/) 和 [Lucide](static/icons/)，保留原始许可说明。