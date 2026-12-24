<p align="center"><img src="assets/icon_128.png" width="84" alt="磐远"></p>

# 磐远发票批量打印助手

<p align="center"><img src="assets/lockup_dark_2400.png" width="360" alt="磐远数智"></p>

**把出差发票一键变成「能交财务的东西」** —— 发票自动识别、分类、改名、生成 Excel 台账、按 A4 实际大小批量打印，一个 Windows 小工具全办了。**完全本地运行，不联网、不上传任何数据，MIT 开源免费。**

[![下载 Windows 版](https://img.shields.io/badge/下载-Windows%20绿色版-blue?style=for-the-badge&logo=windows)](../../releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-233%20passing-brightgreen)]()

<!-- TODO: 放一张 5 秒演示 GIF：左边拖入发票文件夹，右边列表分组+台账生成（录屏工具：ScreenToGif）
![演示](docs/demo.gif) -->

## 📥 下载使用（不用装任何东西）

1. 到 [**Releases**](../../releases/latest) 下载 `磐远发票批量打印助手_绿色版.zip`（约 171MB）
2. 解压到任意文件夹，双击 `磐远发票批量打印助手.exe`
3. 点「➕ 添加文件夹」选中放发票的文件夹，完事

> 解压说明：绿色包自带 RAR/7Z/ZIP 解压能力，你的电脑**不需要装任何解压软件**。

## 🛠 从源码运行 / 打包

```bash
py -3.11 -m pip install -r requirements.txt
py -3.11 main.py                # 图形界面
py -3.11 main.py --cli <目录>    # 无界面全流程
py -3.11 make_fixtures.py       # 生成脱敏测试样例
py -3.11 -m pytest tests -q     # 233 个测试
py -3.11 build_portable.py      # 打包绿色版
```

## ✨ 功能

| 你扔进去 | 你拿到 |
|---|---|
| 一个装满发票的文件夹（PDF / OFD / 拍照图片 / ZIP / 7Z / RAR） | 按「一次出差」自动分组的清单，彩色图标分类 |
| OFD 电子行程单（南航/深航…） | 按票面真实毫米尺寸转好的 PDF |
| 什么都不做 | 自动命名：`20260608-990元-飞机-电子行程单.pdf` |
| 「📊 生成台账」一个点击 | Excel 台账（每段差旅序号重排、滴滴发票+行程单自动配对、用行程真实时间、不重复计钱） |
| 什么都不做（自检） | 自动检查交通是否闭环、住宿是否够天数，主动提示疑似漏票 |
| 身边没有打印机 | 「导出合并 PDF」：按顺序拼成一份 A4 PDF（横竖版自动排），发同事代打 |
| 「▶ 一键打印」一个点击 | 34 张按顺序排队打出：A4、实际大小、酒店横版/行程单竖版自动选 |
| 连不上的公司打印机 | 局域网扫描双击连接；打印服务没开按你的系统（Win7/8/10/11）图文教你开 |

**不用担心搞坏什么**：原始发票一个字节都不会动；你手动改的识别结果、拖的顺序、建的分组全部记住；中途加新发票再扫一次就是增量更新；输出文件夹里你自己放的文件软件绝不碰。

<details>
<summary><strong>更多细节（点击展开）</strong></summary>

- **识别引擎**：PDF/OFD 直接读文本层，图片走本地 OCR（RapidOCR，随包分发）；金额解析支持数电票中文大写（捌拾捌圆肆角整→88.40）；业务日期按"乘车/乘机/入住 > 文件名 > 开票日期"优先级推断
- **差旅分段**：日期聚类 + 住宿区间桥接（周结酒店发票不会把行程切断），可手动拖拽调整并保值
- **打印**：Win32 GDI 按打印机 DPI 1:1 映射（无缩放），横竖版自动、驱动不支持横版时旋转兜底
- **零依赖解压**：ZIP（兼容国内工具 GBK 中文名）/ 7Z（py7zr）/ RAR（内置 RARLAB 官方 UnRAR.dll），全程静默无弹窗
- **安全**：压缩包路径穿越防护；出错必弹框并写 `errors.log`
- **测试**：pytest 233 例（单元/集成/GUI 离屏/冻结包端到端），`--run-frozen` 可测真实 exe
</details>

## ❓ 常见问题

**打印服务被禁用 / 连不上打印机？** 软件会自动检测并按你的系统给两套启用方法（界面步骤图 + 可复制的管理员命令）。

**识别错了？** 右侧直接改，或右键「重新识别本张」；人工改过的字段永远不被自动覆盖。

**RAR 打不开？** 绿色包自带 UnRAR.dll；从源码运行需把 `tools/UnRAR.dll` 放在项目根。

**想改命名格式 / 科目名 / 分段天数？** 「⚙ 设置」里全可调。

## 💬 反馈与定制

作者 **白马河** · 562163514@qq.com · 陕西西咸新区磐远数智科技事务所
功能定制、批量部署、问题反馈（附 `errors.log`）都欢迎，也可提 [Issue](../../issues)。

## License

[MIT](LICENSE) —— 随便用，记得这软件不联网，你的发票只属于你。
