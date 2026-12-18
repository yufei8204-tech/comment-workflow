# 第三方组件与来源

本仓库包含多平台评论采集工作流、文档和合成演示。第三方组件和上游材料保留各自的版权及许可。项目许可不授予任何平台数据、账号或评论正文的权利。

## 运行依赖

依赖在用户选择安装时从软件源获取，仓库未捆绑 Python、浏览器、第三方库或其二进制文件。直接依赖版本见 [requirements.txt](requirements.txt)。

| 组件 | 许可 | 用途 |
| --- | --- | --- |
| [Patchright 1.64.4](https://pypi.org/project/patchright/) | Apache-2.0 | 连接本机专用浏览器，读取页面与正常交互产生的响应 |
| [openpyxl 3.1.5](https://pypi.org/project/openpyxl/) | MIT | 导出与校验 Excel 工作簿 |
| [Python 3](https://www.python.org/) | PSF License | 离线演示、任务调度、SQLite 存储和质检 |

## 参考项目

感谢 Karim Shoair 的 [Scrapling](https://github.com/D4Vinci/Scrapling)。早期工作流使用了它的官方技能作为参考。当前版本的多平台脚本没有直接导入 Scrapling，也未捆绑该技能。为保留上游归属，附上原始参考包内的许可文本。

~~~text
BSD 3-Clause License

Copyright (c) 2024, Karim shoair

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
~~~
