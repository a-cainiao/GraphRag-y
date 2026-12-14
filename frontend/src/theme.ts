import { ref, watch } from 'vue'

export const modes = { system: '跟随系统', light: '浅色', dark: '深色' } as const
type Mode = keyof typeof modes
const saved = localStorage.getItem('ame-theme')
export const mode = ref<Mode>(saved === 'dark' || saved === 'light' ? saved : 'system')
const system = window.matchMedia('(prefers-color-scheme: dark)')

function apply() {
  const dark = mode.value === 'dark' || (mode.value === 'system' && system.matches)
  document.documentElement.classList.toggle('dark', dark)
}
apply()
system.addEventListener('change', apply)
watch(mode, () => {
  localStorage.setItem('ame-theme', mode.value)
  apply()
})
