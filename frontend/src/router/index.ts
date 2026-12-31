import { getToken } from '@/utils/auth'
import { createRouter, createWebHistory } from 'vue-router'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/studio' },
    { path: '/studio', name: 'Studio', component: () => import('@/views/Studio.vue') },
    {
      // account pages, kept from the tutorial scaffold
      path: '/manager',
      name: 'Layouts',
      component: () => import('@/layouts/Layouts.vue'),
      children: [
        { path: 'profile', name: 'Profile', component: () => import('@/views/Profile.vue') },
        { path: 'password', name: 'Password', component: () => import('@/views/Password.vue') },
        { path: 'user', name: 'User', component: () => import('@/views/User.vue') },
        { path: 'costs', name: 'Costs', component: () => import('@/views/Costs.vue') }
      ]
    },
    { path: '/login', name: 'Login', component: () => import('@/views/Login.vue') },
    { path: '/register', name: 'Register', component: () => import('@/views/Register.vue') },
    { path: '/:pathMatch(.*)*', redirect: '/studio' }
  ]
})

router.beforeEach((to) => {
  if (to.path === '/login' || to.path === '/register') return true
  return getToken() ? true : '/login'
})

export default router
