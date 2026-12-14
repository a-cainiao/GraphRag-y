import { test, expect, type Page } from '@playwright/test'

async function login(page: Page) {
  await page.goto('/admin')
  await page.getByPlaceholder('输入管理密码').fill('test-admin-local')
  await page.getByRole('button', { name: '进入管理台' }).click()
  await expect(page.getByRole('heading', { name: '数据概览' })).toBeVisible()
}

async function capture(page: Page, name: string) {
  if (process.env.AME_CAPTURE) {
    await page.screenshot({path: process.env.AME_CAPTURE + '/' + name + '.png', animations: 'disabled'})
  }
}

test('问答、管理员登录、七个管理页以及退出', async ({page}) => {
  const errors: string[] = []
  page.on('pageerror', e => errors.push(e.message))
  page.on('response', r => { if (r.url().includes('/api/') && r.status() >= 400) errors.push(r.url()) })
  await page.setViewportSize({width: 1366, height: 850})
  await page.goto('/chat')
  await expect(page.getByRole('heading', {name: /你好/})).toBeVisible()
  await capture(page, 'welcome')
  await page.getByRole('button', { name: '如何在华董汇发布资源？' }).click()
  await page.getByRole('button', { name: '查看引用 1' }).first().click()
  await page.getByRole('button', {name:'有帮助'}).click()
  await expect(page.getByRole('button', {name:'有帮助'})).toHaveAttribute('aria-pressed','true')
  await expect(page.locator('.el-message')).toHaveCount(0)
  await capture(page, 'chat')
  await page.setViewportSize({width:390,height:844})
  await capture(page, 'mobile')
  await page.setViewportSize({width:1366,height:850})
  await login(page)
  const sections = ['stats','documents','jobs','conversations','feedback','settings','graph']
  for (const section of sections) {
    await page.goto('/admin/' + section)
    await expect(page.locator('.ops-heading h1')).toBeVisible()
    await page.waitForLoadState('networkidle')
    await capture(page, section)
    await page.setViewportSize({width:375,height:812})
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(375)
    await capture(page, section + '-mobile')
    await page.setViewportSize({width:1366,height:850})
  }
  expect(errors).toEqual([])
  await page.getByRole('button',{name:'退出登录'}).click()
  await expect(page.getByPlaceholder('输入管理密码')).toBeVisible()
  expect((await page.request.get('/api/documents')).status()).toBe(401)
})

test('系统支持切换深色模式并验证模拟连接', async ({page}) => {
  await login(page)
  await page.getByRole('link',{name:'系统设置'}).click()
  await page.getByRole('button',{name:/切换主题/}).click()
  await page.getByRole('menuitem',{name:'深色'}).click()
  await expect(page.locator('html')).toHaveClass(/dark/)
  await page.getByRole('button',{name:'测试连接'}).click()
  await expect(page.locator('.result')).toBeVisible()
  await capture(page,'settings-dark')
})
