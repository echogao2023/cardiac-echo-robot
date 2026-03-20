# 贡献指南 / Contributing Guide

感谢您对心脏超声检查机器人项目的关注！我们欢迎任何形式的贡献。

Thank you for your interest in the Cardiac Echo Robot project! We welcome contributions of all kinds.

---

## 如何贡献 / How to Contribute

### 提交 Issue / Submitting Issues

- **Bug 报告**: 请使用 [Bug Report 模板](.github/ISSUE_TEMPLATES/bug_report.md) 提交问题
- **功能建议**: 请使用 [Feature Request 模板](.github/ISSUE_TEMPLATES/feature_request.md) 提交建议
- 提交前请先搜索已有 Issue，避免重复

Before submitting, please search existing issues to avoid duplicates.

### 提交 Pull Request / Submitting PRs

1. **Fork** 本仓库
2. 创建功能分支: `git checkout -b feature/your-feature-name`
3. 提交更改: `git commit -m "feat: 添加xxx功能"`
4. 推送分支: `git push origin feature/your-feature-name`
5. 创建 **Pull Request**，描述清楚你的更改内容和目的

#### PR 要求 / PR Requirements

- 确保代码可以正常运行
- 添加必要的注释（中文或英文均可）
- 如果涉及新功能，请同步更新文档
- 遵循现有代码风格

---

## 代码规范 / Code Style

### Python

- 遵循 PEP 8 规范
- 使用 4 空格缩进
- 类型注解（Type Hints）推荐使用
- 文档字符串使用中文或中英双语
- 变量命名使用 `snake_case`，类名使用 `PascalCase`

### 提交信息格式 / Commit Message Format

```
<type>: <description>

类型 (type):
  feat:     新功能
  fix:      修复 Bug
  docs:     文档更新
  refactor: 代码重构
  test:     测试相关
  chore:    构建/工具相关
```

示例 / Examples:
```
feat: 添加剑突下切面自动定位算法
fix: 修复力传感器数据解析溢出问题
docs: 更新 README 中的端口分配表
```

---

## 开发环境设置 / Development Setup

```bash
# 克隆你的 Fork
git clone https://github.com/<your-username>/cardiac-echo-robot.git
cd cardiac-echo-robot

# 创建虚拟环境
python -m venv venv
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 运行测试
python -m pytest tests/
```

---

## 社区 / Community

- 参与 [GitHub Discussions](https://github.com/echogao2023/cardiac-echo-robot/discussions) 讨论
- 查看 [COMMUNITY.md](COMMUNITY.md) 了解更多社区信息

---

## 许可 / License

提交贡献即表示您同意将代码以 [Apache 2.0](LICENSE) 协议发布。

By contributing, you agree that your contributions will be licensed under the [Apache 2.0 License](LICENSE).
