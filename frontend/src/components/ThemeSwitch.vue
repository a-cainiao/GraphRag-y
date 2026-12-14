<template>
  <el-dropdown trigger="click" @command="select">
    <button class="appearance" :aria-label="'切换主题，当前' + modes[mode]" :title="'主题 · ' + modes[mode]">
      <component :is="icons[mode]" :size="18" />
    </button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item v-for="(label, name) in modes" :key="name" :command="name">
          <component :is="icons[name]" :size="15" style="margin-right:9px" />{{ label }}
          <Check v-if="name === mode" :size="14" style="margin-left:10px;color:var(--ame-brand)" />
        </el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>

<script setup lang="ts">
import { ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import { Check, Moon, Sun, Monitor } from 'lucide-vue-next'
import { mode, modes } from '../theme'
const icons = { dark: Moon, light: Sun, system: Monitor }
function select(next: keyof typeof modes) { mode.value = next }
</script>

<style scoped>
.appearance { padding:0; border:0; display:grid; place-items:center; background:none; color:var(--ame-muted); width:36px; height:36px; border-radius:10px; cursor:pointer }
.appearance:hover { background:var(--ame-tint); color:var(--ame-brand) }
</style>
