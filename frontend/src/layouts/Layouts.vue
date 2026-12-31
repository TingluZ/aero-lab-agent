<!-- Frame for the account pages (profile, password, users). The workstation has its own. -->
<template>
  <div class="frame">
    <header>
      <router-link to="/studio" class="back">← Workstation</router-link>
      <nav>
        <router-link to="/manager/profile">Profile</router-link>
        <router-link to="/manager/password">Password</router-link>
        <template v-if="userInfo?.role === 'admin'">
          <router-link to="/manager/user">Users</router-link>
          <router-link to="/manager/costs">Costs</router-link>
        </template>
      </nav>
      <button class="btn ghost" @click="signOut">Log out</button>
    </header>
    <main><router-view /></main>
  </div>
</template>

<script setup>
import router from '@/router'
import { logout } from '@/utils/auth'
import { useUser } from '@/utils/user'

const { userInfo } = useUser()
const signOut = () => {
  logout()
  router.push('/login')
}
</script>

<style scoped>
.frame {
  min-height: 100vh;
  background: var(--bg);
}
header {
  display: flex;
  align-items: center;
  gap: 24px;
  height: 44px;
  padding: 0 14px;
  border-bottom: 1px solid var(--line);
  background: var(--panel);
}
nav {
  display: flex;
  gap: 16px;
  flex: 1;
}
nav a {
  color: var(--text-2);
}
nav a.router-link-active {
  color: var(--text);
}
main {
  max-width: 900px;
  margin: 0 auto;
  padding: 28px 20px;
}
</style>
