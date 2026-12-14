# 2016年以来中国及周边M≥5.0地震交互地图

支持手机浏览、地图缩放、按年份和震级筛选、震中详情及来源查询。每天北京时间08:15由GitHub Actions自动检查数据并发布，平台排队可能稍延迟，非实时监测；无需电脑保持开机。页面分别显示两个数据源的最近完整更新时间，失败时保留旧数据并显示提示。

- 时间：2016-01-01起；最新截止时间及数量见网页和[data/update-status.json](data/update-status.json)。
- 国内目录：中国地震局年度统计及中国地震台网官方速报；以国内及邻近海域为主，不等同周边各国完整目录。
- USGS区域目录：70°E—145°E、0°—55°N，不代表周边各国全境统计。
- 两份目录独立显示；保留原始震级类型，未换算到同一标度，含达到门槛的余震。

数据来源：[中国地震局](https://www.cea.gov.cn/cea/dzpd/zqsd-lsdz/dztj/index.html)、[USGS ComCat](https://earthquake.usgs.gov/fdsnws/event/1/)。地理边界来源：阿里云DataV、Natural Earth；交互地图使用Leaflet 1.9.4。

网页全部地图数据和程序已嵌入index.html，不依赖在线底图服务。

新增5.0—5.4和5.5—5.9两档小号蓝绿点。震级菜单可筛回M≥6.0，原网址保持不变。

年份支持同时勾选多个，可全选或清空；地图、数量、图例和导出清单同步展示所选年份的合并结果。

## 2026-12-14更新

新增甘肃会宁地震：中国地震台网正式测定5.8级（05:13:19，北京时间），USGS首选震级5.4，两个目录分别保留原值和震中坐标。年度栏目尚未列出该事件，国内版依据[安徽省地震局发布](https://www.ahdzj.gov.cn/content/detail/6b1f0db39a0be8a5150e06f4.html)并经[应急管理部通报](https://www.mem.gov.cn/xw/yjyw/202612/t20261214_742516.shtml)交叉核对后补入；来源定位在数据属性中保留。USGS另补入上次截止时间之后的12月13日马里亚纳群岛地区5.0级地震。旧记录未删改。

## 每日自动更新

- 云端任务：[Daily earthquake update](https://github.com/XiaMaoyao/china-earthquakes-2016-m6/actions/workflows/daily-update.yml)，每天北京时间08:15，支持手动运行。原网址和二维码不变。
- 自动抓取USGS完整区域目录并核对count；抓取国内当年年度栏目（年初同时检查上一年），用[台网官方目录](https://www.ceic.ac.cn/)中的国内及邻近海域M≥5事件补充速报。保留历史记录、原始震级类型和独立来源；不把USGS数值改成台网数值。
- 数据获取或校验失败时保留该来源旧数据，显示失败和最后成功时间；不会将空响应发布成空地图。上游参数修订、增加和移除记录见[data/latest-update.json](data/latest-update.json)，历史快照保存在提交记录。
- 每次运行的原始响应、完整请求URL和SHA256作为Actions的`earthquake-source-audit`附件保存30天，可供复核。
- 页面年份菜单随年份自动延伸，保留多选、震级筛选、动态图例和CSV导出。
- 自动更新器只使用Python标准库。执行`python -m unittest discover -s tests -v`核验；`python scripts/update_earthquakes.py`手动刷新。
