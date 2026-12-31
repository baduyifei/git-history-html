# 本地版本管理

本 Skill 使用独立的本地 Git 仓库。脚本、固定模板、调用说明及测试按独立且已验证的改动提交。版本以本仓库的提交编号为准，只有在明确要求发布时才创建版本标签和发布产物。

用 `python3 -B -m unittest discover -s tests` 运行回归测试。提交后运行 `python3 -B scripts/generate.py` 并用 `--check` 验证。生成的 HTML、测试仓库、用户项目配置和预览数据不参与提交或发布。
