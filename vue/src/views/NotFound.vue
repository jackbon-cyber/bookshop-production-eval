<template>
  <div class="not-found">
    <h1>404</h1>
    <p>页面走丢了，也许它被夹在某一本书里。</p>
    <div class="bs-flex" style="justify-content: center; gap: 10px">
      <el-button type="primary" @click="$router.replace('/front/hall')">去图书大厅</el-button>
      <el-button @click="$router.replace('/login')">去登录</el-button>
    </div>
  </div>
</template>

<style scoped>
.not-found {
  padding: 90px 20px;
  text-align: center;
}
h1 {
  font-size: 76px;
  margin: 0;
  color: var(--bs-primary);
}
p {
  color: var(--bs-text-sub);
  margin: 8px 0 22px;
}
</style>
