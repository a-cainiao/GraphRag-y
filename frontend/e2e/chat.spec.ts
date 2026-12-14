import { expect, test, type Page } from '@playwright/test'

const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })
const question = '如何在华董汇发布资源？'

test('提问、引用、评价和会话管理可跨刷新恢复', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.goto('/chat')
  await page.getByRole('main').getByRole('button', { name: question, exact: true }).click()
  const cite = button(page, '查看引用 1').first()
  await cite.click()
  const quote = page.getByRole('region', { name: '引用原文' })
  await expect(quote).toBeVisible()
  const excerpt = await quote.locator('.quote').innerText()
  expect(excerpt.length).toBeGreaterThan(10)
  await button(page, '有帮助').click()
  await expect(button(page, '有帮助')).toHaveAttribute('aria-pressed', 'true')
  await page.reload()
  const nav = page.getByRole('navigation', { name: '对话记录' })
  await nav.getByRole('button', { name: question, exact: true }).click()
  await expect(button(page, '有帮助')).toHaveAttribute('aria-pressed', 'true')
  await cite.click()
  await expect(quote.locator('.quote')).toHaveText(excerpt)

  await button(page, question + '的更多操作').click()
  await page.getByRole('menuitem', { name: '重命名' }).click()
  const rename = page.getByRole('dialog', { name: '重命名对话' })
  await rename.getByRole('textbox').fill('资源发布流程')
  await rename.getByRole('button', { name: '保存' }).click()
  await expect(button(page, '资源发布流程')).toBeVisible()
  const search = page.getByRole('searchbox', { name: '搜索对话' })
  await search.fill('找不到的标题')
  await expect(nav).toContainText('没有匹配的对话')
  await search.fill('资源发布')
  await button(page, '资源发布流程的更多操作').click()
  await page.getByRole('menuitem', { name: '删除' }).click()
  await page.getByRole('dialog', { name: '删除对话' }).getByRole('button', { name: '删除', exact: true }).click()
  await expect(nav).toContainText('没有匹配的对话')
  await expect(page.getByRole('heading', { name: /你好/ })).toBeVisible()
})

test('窄屏可切换会话并查阅来源，页面无横向溢出', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  await page.goto('/chat')
  await page.getByRole('main').getByRole('button', { name: question, exact: true }).click()
  await expect(button(page, '有帮助')).toBeVisible()
  await button(page, '新建对话').click()
  await button(page, '切换对话记录').click()
  await page.getByRole('navigation', { name: '对话记录' }).getByRole('button', { name: question, exact: true }).click()
  await button(page, '查看引用 1').first().click()
  await expect(page.getByRole('region', { name: '引用原文' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(360)
})

test('流被中断后可重试，主动停止不会自动重发', async ({ page }) => {
  let posts = 0
  let finish!: () => void
  const release = new Promise<void>(resolve => { finish = resolve })
  await page.route('**/api/chat/stream', async route => {
    posts++
    if (posts === 2) await release
    await route.fulfill({ contentType: 'text/event-stream', body: 'event: delta\ndata: {"content":"**部分回答**"}\n\n' })
  })
  await page.goto('/chat')
  const input = page.getByRole('textbox', { name: '输入你的问题' })
  await input.fill('保留用户原文 [5]')
  await input.press('Shift+Enter')
  await expect(input).toHaveValue('保留用户原文 [5]\n')
  await expect(button(page, '发送')).toBeEnabled()
  await input.press('Enter')
  await expect(page.getByText('保留用户原文 [5]', { exact: true })).toBeVisible()
  await expect(page.locator('.answer strong')).toHaveText('部分回答')
  await expect(page.getByText('连接已中断，回答可能不完整。')).toBeVisible()
  await button(page, '重试').click()
  try {
    await expect.poll(() => posts).toBe(2)
    await button(page, '停止').click()
    await expect(page.getByText('已停止生成')).toBeVisible()
  } finally {
    finish()
  }
  await expect(button(page, '发送')).toBeVisible()
  expect(posts).toBe(2)
})
