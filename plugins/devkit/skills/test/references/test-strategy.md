# 全层测试策略与自动化浏览器（E2E）规范

> 融合自 Testing Trophy、Anthropic `webapp-testing`、`playwright-skill` 与 `verification-before-completion` 实践，供 `/devkit:test` 在编写、执行与诊断三层测试时按需查阅。

---

## 1. 三层验证分级策略

按「反馈最快、定位最准」顺序推进，前一层未通过时不盲目跑高成本全量 E2E：

| 层级 | 验证重点 | 典型命令示例 | 执行策略 |
| :--- | :--- | :--- | :--- |
| **Layer 1 · 编译与静态检查** | 语法、类型契约、依赖解析、生产构建产物 | `tsc --noEmit` / `npm run build` / `mvn test-compile` / `go build ./...` / `cargo check` | 每次改动必跑，优先捕获编译与类型破坏 |
| **Layer 2 · 单元与集成测试** | 领域逻辑、状态转换、边界值、异常路径、数据库/模块协作 | `vitest run <file>` / `jest <file>` / `pytest <file>` / `go test ./...` | 优先定向跑受影响模块；通过 `worker.sh verify` 自动单 worker 限流 |
| **Layer 3 · 端到端浏览器 E2E** | 真实 DOM 渲染、用户交互闭环、路由跳转、鉴权、接口联调与视觉状态 | `npx playwright test <spec>` / 浏览器自动化脚本 | 覆盖关键核心旅程 + 异常态；失败必抓控制台错误、网络状态与截图/Trace |

---

## 2. 单元测试质量红线

- **测行为，不测实现细节**：断言函数返回值、状态变化、持久化结果或对外可见 DOM，避免把测试绑死在私有函数名或内部调用顺序上。
- **反虚假通过**：禁止只断言 `expect(mockFn).toHaveBeenCalled()` 却不校验真实业务结果；修复 Bug 时必须证明「新测试在修复前失败、修复后通过」。
- **零外部不确定性**：屏蔽真实时间、随机数、外部公网 API 与共享全局状态，保证重复运行结果 100% 确定。
- **边界必测**：至少覆盖正常路径、空值/边界值、错误/异常分支三类输入。

---

## 3. 自动化浏览器 E2E（Playwright）工程铁律

### 定位器优先级（从高到低）
1. `page.getByRole('button', { name: '...' })`（首选：天然顺带验证语义与可访问性）
2. `page.getByLabel('...')` / `page.getByPlaceholder('...')`（表单控件）
3. `page.getByTestId('...')`（无明确语义角色的复杂容器）
4. `page.getByText('...')`（明确文案断言）
- **禁止**：脆性深层 CSS class 链（如 `div > div.modal > button.btn-primary`）与易碎 XPath。

### 防 Flaky 与状态隔离
- **严禁硬编码等待**：禁止 `page.waitForTimeout(3000)` 或 `sleep`；改用 Web-First 自动重试断言（`await expect(locator).toBeVisible()`）或显式等待响应（`await page.waitForResponse(...)`）。
- **用例间零串味**：每个用例独立准备数据（`beforeEach` / API Fixture / `page.route()` Mock），不依赖上一条用例留下的登录态或数据库脏数据。
- **服务与环境安全**：优先复用工作树已运行的本地服务，自启服务须在 `finally` / `webServer` 中确保回收；**严禁对生产环境执行写操作 E2E**。

### 运行态零报错与失败诊断闭环
- 在 E2E 夹具中尽早挂载监听：
  - `page.on('pageerror', ...)`：捕获未处理前端异常
  - `page.on('console', ...)`：收集 `error` 级日志（过滤已知无害的第三方噪声）
  - `page.on('response', ...)`：监控关键业务 API 的 4xx / 5xx 失败
- 推荐失败取证配置：`trace: 'retain-on-failure'`、`screenshot: 'only-on-failure'`，产物统一输出至 `.gitignore` 忽略目录（如 `test-results/`、`playwright-report/`），切勿提交临时截图或视频到 Git 仓库。
