import { createRouter, createWebHistory } from 'vue-router'

import Overview from '@/views/Overview.vue'
import InspectionPackagesView from '@/views/InspectionPackagesView.vue'
import WorkbenchView from '@/views/WorkbenchView.vue'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'overview', component: Overview },
    { path: '/inspection_package', name: 'inspection-package', component: InspectionPackagesView },
    { path: '/:moduleKey', name: 'module', component: WorkbenchView, props: true },
  ],
})

export default router
