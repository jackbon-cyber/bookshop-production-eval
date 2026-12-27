-- ============================================================
-- 多 Agent 图书推荐与阅读规划系统 · 管理员表（仓库根脚本）
-- 与 recommendation_system/ 目录同级，需先于 sql/book_system.sql 导入
--   mysql -uroot -p --default-character-set=utf8mb4 < recommendation_system.sql
-- ============================================================

CREATE DATABASE IF NOT EXISTS `recommendation_system` DEFAULT CHARSET utf8mb4;
USE `recommendation_system`;


-- ---------- sys_admin · 管理员（登录后台） ----------

DROP TABLE IF EXISTS `sys_admin`;
CREATE TABLE `sys_admin` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `username` varchar(64) NOT NULL,
  `password` varchar(128) NULL,
  `nickname` varchar(64) NULL,
  `role` varchar(16) NULL,
  `avatar` varchar(255) NULL,
  `phone` varchar(32) NULL,
  `status` int NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  UNIQUE INDEX `uk_username` (`username`),
  INDEX `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='管理员（登录后台）';


-- 默认管理员：登录名 admin，初始口令 admin（仅作本地演示，首次登录后请立即用 /updatePassword 改掉）
-- 安全修复 DEF-002：password 列为 pbkdf2_sha256 摘要，不再明文存储；
-- 存量库（旧脚本导入的明文）会在服务启动时由 bootstrap.migrate_plaintext_passwords() 自动升级。
-- 如需自行生成新摘要：python docs/testing/scripts_gen_hash.py <明文口令>

INSERT INTO `sys_admin` (`id`, `username`, `password`, `nickname`, `role`, `avatar`, `phone`, `status`, `createTime`, `updateTime`) VALUES
  (1, 'admin', 'pbkdf2_sha256$120000$467a8b49c304d60b148384c0bfa0be17$f52485abc810ba8fa9728a6231410865eb36a9b82733b3753c6a853acd37f324', '系统管理员', 'admin', '', '13800000000', 1, NOW(), NOW());
