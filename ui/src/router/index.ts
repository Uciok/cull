import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'start', component: () => import('../views/StartView.vue') },
    {
      path: '/jobs/:id',
      name: 'review',
      component: () => import('../views/ReviewView.vue'),
      props: true,
    },
  ],
})

export default router
