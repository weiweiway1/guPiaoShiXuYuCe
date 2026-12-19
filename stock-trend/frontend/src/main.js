import { createApp } from 'vue'
import { createPinia } from 'pinia'
import {
  ElAlert, ElButton, ElCard, ElCol, ElConfigProvider, ElDatePicker,
  ElEmpty, ElForm, ElFormItem, ElOption, ElRadioButton, ElRadioGroup, ElRow,
  ElSelect, ElSwitch, ElTable, ElTableColumn, ElTag,
} from 'element-plus'
import 'element-plus/dist/index.css'
import App from './App.vue'
import router from './router'
import './style.css'

const app = createApp(App)
for (const component of [
  ElAlert, ElButton, ElCard, ElCol, ElConfigProvider, ElDatePicker,
  ElEmpty, ElForm, ElFormItem, ElOption, ElRadioButton, ElRadioGroup, ElRow,
  ElSelect, ElSwitch, ElTable, ElTableColumn, ElTag,
]) app.component(component.name, component)
app.use(createPinia()).use(router).mount('#app')
