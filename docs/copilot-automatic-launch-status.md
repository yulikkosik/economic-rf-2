# Автоматичний запуск Copilot: перевірений стан

Дата перевірки: 2026-12-17.

## Результат

Для цього публічного репозиторію не підтверджено доступного безкоштовного
способу автоматично запускати Copilot coding agent. Сам по собі GitHub Actions
`workflow_dispatch` або коментар до issue не запускає агента; він працює лише
як тригер уже налаштованого Agentic Workflow чи Automation.

## Підтверджені факти

- Офіційна документація GitHub описує **Copilot Automations**, які можуть
  запускатися за розкладом, подією або API. Вони доступні лише для приватних або
  внутрішніх репозиторіїв, потребують сумісного плану Copilot, а кожен запуск
  використовує AI credits та хвилини GitHub Actions.
- Офіційна документація також описує **GitHub Agentic Workflows** у GitHub
  Actions. Вони підтримують Copilot, але потребують Copilot-плану й доступу до
  Copilot-запитів; використання списує AI credits та хвилини Actions. Це не
  підтверджено як доступний або безкоштовний варіант для цього репозиторію.
- Перевірена через GitHub MCP API-конфігурація цього репозиторію відповіла
  `automations_enabled=false` і `can_manage_automations=false`; запит переліку
  Automations через той самий сервіс відповів `404`. Це узгоджується з публічною
  видимістю репозиторію та офіційною вимогою приватного або внутрішнього
  репозиторію.
- Запуск Gemini workflow `49901472377` завершився помилкою HTTP 429 через
  перевищення ліміту безкоштовного тарифу Gemini. Крок із тестами та збереженням
  коду був пропущений. Це був запуск Gemini, а не Copilot.

## Практичне рішення

Не створювати зараз API-виклик або workflow, що удає успішний запуск Copilot.
Звичайні Actions можна використовувати для тестів і детермінованої обробки
даних, але це не запускає Copilot. Перш ніж налаштовувати Copilot Automations
або Agentic Workflows, власник має окремо підтвердити доступність плану й
прийнятність витрат AI credits та Actions; після цього треба перевірити
можливість запуску саме в цьому репозиторії.

## Офіційна документація

- [Copilot automations: доступність, API та оплата](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/about-automations)
- [Створення Copilot automations](https://docs.github.com/en/copilot/how-tos/use-copilot-agents/cloud-agent/create-automations)
- [GitHub Agentic Workflows: вимоги, Copilot і оплата](https://docs.github.com/en/copilot/concepts/agent-capabilities/agent-powered-workflows-and-operations/about-github-agentic-workflows)
- [Створення Agentic Workflows](https://docs.github.com/en/copilot/how-tos/github-agentic-workflows/creating-github-agentic-workflows)
