-- ============================================================
-- 多 Agent 图书推荐与阅读规划系统 · 业务库脚本
-- 生成方式：python fastapi-app/scripts/gen_sql.py（请勿手工编辑结构部分）
-- 导入顺序：先 recommendation_system.sql（管理员表），再本文件
--   mysql -uroot -p --default-character-set=utf8mb4 recommendation_system < sql/book_system.sql
-- ============================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;


-- ---------- app_user · 读者用户 ----------

DROP TABLE IF EXISTS `app_user`;
CREATE TABLE `app_user` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `username` varchar(64) NOT NULL,
  `password` varchar(255) NULL,
  `nickname` varchar(64) NULL,
  `avatar` varchar(255) NULL,
  `phone` varchar(32) NULL,
  `signature` varchar(255) NULL,
  `role` varchar(16) NULL,
  `status` int NULL,
  `profileVersion` int NULL,
  `profileText` text NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  UNIQUE INDEX `uk_username` (`username`),
  INDEX `idx_status` (`status`),
  INDEX `idx_createTime` (`createTime`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='读者用户';



-- ---------- book · 图书主表 ----------

DROP TABLE IF EXISTS `book`;
CREATE TABLE `book` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `title` varchar(128) NOT NULL,
  `author` varchar(128) NULL,
  `publisher` varchar(128) NULL,
  `category` varchar(64) NULL,
  `tags` varchar(255) NULL,
  `isbn` varchar(32) NULL,
  `description` text NULL,
  `pages` int NULL,
  `price` double NULL,
  `rating` double NULL,
  `ratingCount` int NULL,
  `heat` int NULL,
  `difficulty` int NULL,
  `cover` varchar(255) NULL,
  `coverSource` varchar(32) NULL,
  `status` int NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_category` (`category`),
  INDEX `idx_heat` (`heat`),
  INDEX `idx_rating` (`rating`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='图书主表';



-- ---------- book_shelf · 读者书架（想读/在读/已读） ----------

DROP TABLE IF EXISTS `book_shelf`;
CREATE TABLE `book_shelf` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `userId` int NOT NULL,
  `bookId` int NOT NULL,
  `status` varchar(16) NULL,
  `rating` double NULL,
  `progress` int NULL,
  `comment` text NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_user` (`userId`),
  INDEX `idx_book` (`bookId`),
  UNIQUE INDEX `uk_user_book` (`userId`, `bookId`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='读者书架（想读/在读/已读）';



-- ---------- reading_plan · 阅读计划 ----------

DROP TABLE IF EXISTS `reading_plan`;
CREATE TABLE `reading_plan` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `userId` int NOT NULL,
  `name` varchar(128) NULL,
  `goal` text NULL,
  `bookIds` varchar(255) NULL,
  `days` int NULL,
  `dailyMinutes` int NULL,
  `totalMinutes` int NULL,
  `progress` int NULL,
  `status` varchar(16) NULL,
  `source` varchar(16) NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_user` (`userId`),
  INDEX `idx_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='阅读计划';



-- ---------- plan_task · 阅读计划逐日任务 ----------

DROP TABLE IF EXISTS `plan_task`;
CREATE TABLE `plan_task` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `planId` int NOT NULL,
  `userId` int NOT NULL,
  `dayIndex` int NULL,
  `date` varchar(16) NULL,
  `bookId` int NULL,
  `bookTitle` varchar(128) NULL,
  `pages` int NULL,
  `minutes` int NULL,
  `task` varchar(255) NULL,
  `checked` int NULL,
  `checkTime` datetime NULL,
  `createTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_plan` (`planId`),
  INDEX `idx_user_date` (`userId`, `date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='阅读计划逐日任务';



-- ---------- chat_message · AI 对话消息 ----------

DROP TABLE IF EXISTS `chat_message`;
CREATE TABLE `chat_message` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `userId` int NULL,
  `sessionId` varchar(64) NOT NULL,
  `role` varchar(16) NOT NULL,
  `content` text NULL,
  `intent` varchar(32) NULL,
  `refs` text NULL,
  `hasImage` int NULL,
  `tokens` int NULL,
  `createTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_user_session` (`userId`, `sessionId`),
  INDEX `idx_createTime` (`createTime`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='AI 对话消息';



-- ---------- agent_run_log · Agent 节点执行轨迹 ----------

DROP TABLE IF EXISTS `agent_run_log`;
CREATE TABLE `agent_run_log` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `runId` varchar(64) NULL,
  `userId` int NULL,
  `sessionId` varchar(64) NULL,
  `node` varchar(32) NOT NULL,
  `intent` varchar(32) NULL,
  `engine` varchar(16) NULL,
  `inputs` text NULL,
  `outputs` text NULL,
  `toolCalls` text NULL,
  `costMs` int NULL,
  `status` varchar(16) NULL,
  `error` text NULL,
  `createTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_run` (`runId`),
  INDEX `idx_node` (`node`),
  INDEX `idx_createTime` (`createTime`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='Agent 节点执行轨迹';



-- ---------- memory_record · 跨会话长期记忆 ----------

DROP TABLE IF EXISTS `memory_record`;
CREATE TABLE `memory_record` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `userId` int NOT NULL,
  `type` varchar(16) NULL,
  `content` text NULL,
  `tags` varchar(255) NULL,
  `weight` int NULL,
  `source` varchar(16) NULL,
  `sessionId` varchar(64) NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_user_weight` (`userId`, `weight`),
  INDEX `idx_type` (`type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='跨会话长期记忆';



-- ---------- sys_notice · 系统公告 ----------

DROP TABLE IF EXISTS `sys_notice`;
CREATE TABLE `sys_notice` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `title` varchar(128) NOT NULL,
  `content` text NULL,
  `type` varchar(16) NULL,
  `top` int NULL,
  `status` int NULL,
  `views` int NULL,
  `publisher` varchar(64) NULL,
  `createTime` datetime NULL,
  `updateTime` datetime NULL,
  PRIMARY KEY (`id`),
  INDEX `idx_top` (`top`, `createTime`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='系统公告';



-- ---------- llm_config · 大模型配置（管理端可视化维护，热生效） ----------

DROP TABLE IF EXISTS `llm_config`;
CREATE TABLE `llm_config` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `key` varchar(64) NOT NULL,
  `value` varchar(255) NULL,
  `remark` varchar(255) NULL,
  `secret` int NULL,
  `editable` int NULL,
  `updateTime` datetime NULL,
  `createTime` datetime NULL,
  PRIMARY KEY (`id`),
  UNIQUE INDEX `uk_key` (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='大模型配置（管理端可视化维护，热生效）';



-- ---------- prompt_template · Prompt 模板（DB 优先于内置默认） ----------

DROP TABLE IF EXISTS `prompt_template`;
CREATE TABLE `prompt_template` (
  `id` int NOT NULL AUTO_INCREMENT COMMENT '主键',
  `pkey` varchar(64) NOT NULL,
  `name` varchar(128) NULL,
  `node` varchar(32) NULL,
  `content` text NULL,
  `enabled` int NULL,
  `remark` varchar(255) NULL,
  `updateTime` datetime NULL,
  `createTime` datetime NULL,
  PRIMARY KEY (`id`),
  UNIQUE INDEX `uk_pkey` (`pkey`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci COMMENT='Prompt 模板（DB 优先于内置默认）';



-- ============================================================
-- 种子数据
-- ============================================================

-- 图书 43 本

INSERT INTO `book` (`id`, `title`, `author`, `publisher`, `category`, `tags`, `isbn`, `pages`, `price`, `rating`, `ratingCount`, `heat`, `difficulty`, `description`, `cover`, `coverSource`, `status`, `createTime`, `updateTime`) VALUES
  (1, '三体', '刘慈欣', '重庆出版社', '科幻', '硬核,宇宙,雨果奖', '9787536692930', 302, 23.0, 4.6, 2906, 4240, 3, '地球文明向宇宙发出的一声啼鸣，牵动了两个世界的生死博弈。浩大的宇宙社会学图景，中国科幻的里程碑之作。', '', 'local', 1, NOW(), NOW()),
  (2, '球状闪电', '刘慈欣', '四川科学技术出版社', '科幻', '硬核,物理,战争', '9787536472029', 320, 25.0, 4.5, 2960, 4156, 3, '一种神秘的球状闪电毁掉了陈博士的童年，他穷尽一生追寻真相，却打开了通往宏观量子世界的大门。', '', 'local', 1, NOW(), NOW()),
  (3, '流浪地球', '刘慈欣', '万卷出版公司', '科幻', '短篇,宇宙,灾难', '9787547023976', 260, 22.0, 4.4, 2780, 4046, 2, '太阳即将毁灭，人类带着地球逃离太阳系。收录刘慈欣多部中短篇代表作，硬核与浪漫并存。', '', 'local', 1, NOW(), NOW()),
  (4, '银河帝国：基地', '艾萨克·阿西莫夫', '江苏文艺出版社', '科幻', '经典,心理史学,帝国', '9787539959911', 245, 26.0, 4.5, 2735, 4131, 3, '心理史学预言银河帝国即将灭亡，谢顿博士把一群科学家送到天涯尽头，建立基地以保存人类文明。', '', 'local', 1, NOW(), NOW()),
  (5, '沙丘', '弗兰克·赫伯特', '江苏凤凰文艺出版社', '科幻', '史诗,生态,政治', '9787539995322', 560, 68.0, 4.3, 3680, 4056, 4, '沙漠星球厄拉科斯上的香料争夺，交织着宗教、生态与权力的宏大叙事，雨果奖与星云奖双料作品。', '', 'local', 1, NOW(), NOW()),
  (6, '你当像鸟飞往你的山', '塔拉·韦斯特弗', '南海出版公司', '文学小说', '自传,成长,教育', '9787544276986', 354, 39.5, 4.5, 3062, 4168, 2, '一个十七岁前从未踏入教室的女孩，靠教育走出大山的原生家庭，最终抵达自己人生的山峰。', '', 'local', 1, NOW(), NOW()),
  (7, '百年孤独', '加西亚·马尔克斯', '南海出版公司', '文学小说', '魔幻现实,经典,诺奖', '9787544253994', 360, 39.5, 4.4, 3080, 4080, 4, '布恩迪亚家族七代人的百年兴衰，魔幻现实主义的巅峰之作，一部浓缩的拉丁美洲历史。', '', 'local', 1, NOW(), NOW()),
  (8, '活着', '余华', '作家出版社', '文学小说', '现实,经典,苦难', '9787506365437', 191, 20.0, 4.7, 2573, 4293, 1, '福贵一生的苦难史，在失去一切之后仍选择活着。余华用极简的笔触写出中国人最深的坚韧。', '', 'local', 1, NOW(), NOW()),
  (9, '许三观卖血记', '余华', '作家出版社', '文学小说', '现实,家庭,时代', '9787506365444', 240, 28.0, 4.5, 2720, 4130, 2, '许三观靠卖血渡过人生一道道难关，用荒诞写尽温情与辛酸。', '', 'local', 1, NOW(), NOW()),
  (10, '平凡的世界', '路遥', '北京十月文艺出版社', '文学小说', '现实主义,成长,茅盾文学奖', '9787530216781', 1631, 108.0, 4.5, 6893, 4593, 3, '孙少安、孙少平兄弟在黄土高原上的奋斗史，茅盾文学奖作品，几代人的青春记忆。', '', 'local', 1, NOW(), NOW()),
  (11, '白夜行', '东野圭吾', '南海出版公司', '文学小说', '推理,悬疑,人性', '9787544248778', 467, 38.0, 4.5, 3401, 4205, 3, '十九年的白光与黑夜，一桩未结的案件串起两个互为镜像的人生，东野圭吾的社会派巅峰。', '', 'local', 1, NOW(), NOW()),
  (12, '嫌疑人 X 的献身', '东野圭吾', '南海出版公司', '文学小说', '推理,悬疑,爱情', '9787544254847', 260, 28.0, 4.4, 2780, 4046, 2, '数学天才用一场精密到极致的诡计，为爱献祭一切。直木奖作品，逻辑与情感的双重暴击。', '', 'local', 1, NOW(), NOW()),
  (13, '人类简史', '尤瓦尔·赫拉利', '中信出版社', '历史', '认知,文明,畅销', '9787508647357', 440, 68.0, 4.4, 3320, 4106, 3, '从认知革命到科学革命，人类如何成为地球的主宰？一部颠覆看世界方式的宏观历史。', '', 'local', 1, NOW(), NOW()),
  (14, '万历十五年', '黄仁宇', '中华书局', '历史', '明史,大历史观,经典', '9787101054491', 286, 25.0, 4.5, 2858, 4145, 3, '以 1587 年为切口，用万历皇帝、张居正、海瑞等人的命运，解释中国传统社会的结构性困境。', '', 'local', 1, NOW(), NOW()),
  (15, '明朝那些事儿', '当年明月', '浙江人民出版社', '历史', '通俗,明史,幽默', '9787213075080', 1420, 358.0, 4.5, 6260, 4523, 1, '把二百七十六年的明朝写得像小说一样好看，通俗历史写作的标杆之作。', '', 'local', 1, NOW(), NOW()),
  (16, '枪炮、病菌与钢铁', '贾雷德·戴蒙德', '上海译文出版社', '历史', '文明,地理,普利策奖', '9787532781477', 480, 68.0, 4.3, 3440, 4030, 4, '为什么是欧洲征服了世界而非相反？地理与生态如何塑造了人类社会的不平等。', '', 'local', 1, NOW(), NOW()),
  (17, '资治通鉴（精选本）', '司马光', '中华书局', '历史', '编年体,政治,古典', '9787101081398', 1200, 128.0, 4.6, 5600, 4540, 5, '十九年编成的编年体通史，帝王将相的治国得失录，读史明智的经典。', '', 'local', 1, NOW(), NOW()),
  (18, '国富论', '亚当·斯密', '商务印书馆', '经济', '古典,市场经济,经济学', '9787100151826', 700, 88.0, 4.2, 4100, 4013, 4, '现代经济学的起点：分工、看不见的手与市场秩序，理解财富如何产生。', '', 'local', 1, NOW(), NOW()),
  (19, '思考，快与慢', '丹尼尔·卡尼曼', '中信出版社', '经济', '行为经济学,决策,诺奖', '9787508686776', 422, 69.0, 4.2, 3266, 3920, 3, '系统 1 的直觉与系统 2 的理性如何左右我们的判断，行为经济学奠基之作。', '', 'local', 1, NOW(), NOW()),
  (20, '薛兆丰经济学讲义', '薛兆丰', '中信出版社', '经济', '入门,通俗,生活', '9787521700125', 512, 68.0, 4.3, 3536, 4040, 1, '把价格、成本、竞争、信息不对称讲成生活中的常识，零基础的经济学入门第一课。', '', 'local', 1, NOW(), NOW()),
  (21, '贫穷的本质', '阿比吉特·班纳吉', '中信出版社', '经济', '发展经济学,扶贫,诺奖', '9787508683843', 340, 58.0, 4.1, 3020, 3803, 3, '用随机对照实验追问穷人为什么穷，重新理解教育、健康与信贷。', '', 'local', 1, NOW(), NOW()),
  (22, '置身事内', '兰小欢', '上海人民出版社', '经济', '中国政府,经济,土地财政', '9787208171336', 340, 65.0, 4.6, 3020, 4253, 2, '从地方政府与土地财政切入，讲清中国经济运行背后的真实逻辑。', '', 'local', 1, NOW(), NOW()),
  (23, '非暴力沟通', '马歇尔·卢森堡', '华夏出版社', '心理', '沟通,情绪,实操', '9787508047780', 230, 36.0, 4.3, 2690, 3946, 1, '观察、感受、需要、请求四步法，把冲突对话变成彼此理解的桥梁。', '', 'local', 1, NOW(), NOW()),
  (24, '被讨厌的勇气', '岸见一郎', '机械工业出版社', '心理', '阿德勒,自我成长,对话', '9787111495482', 230, 39.8, 4.2, 2690, 3856, 1, '以青年与哲人的对话形式讲阿德勒心理学：一切烦恼都来自人际关系，幸福的起点是被讨厌的勇气。', '', 'local', 1, NOW(), NOW()),
  (25, '认知觉醒', '周岭', '人民邮电出版社', '心理', '自我成长,元认知,习惯', '9787115541108', 280, 59.8, 4.4, 2840, 4053, 1, '从脑科学角度讲透注意力、情绪与习惯，给普通人的可操作成长方法。', '', 'local', 1, NOW(), NOW()),
  (26, '心流', '米哈里·契克森米哈赖', '中信出版社', '心理', '幸福感,专注,积极心理学', '9787508686778', 320, 49.0, 4.1, 2960, 3796, 3, '最优体验心理学：当挑战与技能匹配时，人会进入忘我的愉悦状态。', '', 'local', 1, NOW(), NOW()),
  (27, '原子习惯', '詹姆斯·克利尔', '北京联合出版公司', '心理', '习惯,方法论,自我提升', '9787559648420', 320, 56.0, 4.5, 2960, 4156, 1, '让改变发生的最小单位：提示、渴望、反应、奖励四步，构建好习惯、拆解坏习惯。', '', 'local', 1, NOW(), NOW()),
  (28, 'Python 编程：从入门到实践', '埃里克·马瑟斯', '人民邮电出版社', '技术', '编程,入门,实战', '9787115546080', 459, 89.8, 4.5, 3377, 4203, 2, '基础语法 + 三个真实项目（游戏、数据可视化、Web 应用），最被推荐的 Python 入门书。', '', 'local', 1, NOW(), NOW()),
  (29, '深入理解计算机系统', 'Randal E. Bryant', '机械工业出版社', '技术', '系统,底层,教材', '9787111544937', 737, 139.0, 4.7, 4211, 4475, 5, '从程序员视角理解计算机系统：数据表示、链接、内存、并发，打通软硬件的鸿沟。', '', 'local', 1, NOW(), NOW()),
  (30, '设计数据密集型应用', 'Martin Kleppmann', '中国电力出版社', '技术', '分布式,数据库,架构', '9787515354128', 616, 108.0, 4.8, 3848, 4525, 4, 'DDIA：可靠性、可扩展性与可维护性的设计原则，后端与架构师的必读书。', '', 'local', 1, NOW(), NOW()),
  (31, '算法导论', 'Thomas H. Cormen', '机械工业出版社', '技术', '算法,教材,经典', '9787111407010', 780, 128.0, 4.5, 4340, 4310, 5, '算法领域的百科全书，从排序到 NP 完全问题，严谨且完备。', '', 'local', 1, NOW(), NOW()),
  (32, '图解 HTTP', '上野宣', '人民邮电出版社', '技术', '网络,入门,图解', '9787115353683', 258, 49.0, 4.2, 2774, 3866, 1, '用漫画和图示讲清 HTTP 协议、Cookie、缓存与 HTTPS，前端与后端的网络第一课。', '', 'local', 1, NOW(), NOW()),
  (33, '时间简史', '史蒂芬·霍金', '湖南科学技术出版社', '科普', '宇宙,物理,畅销', '9787535732309', 214, 45.0, 4.3, 2642, 3941, 3, '从黑洞到大爆炸，霍金写给大众的现代宇宙学入门。', '', 'local', 1, NOW(), NOW()),
  (34, '自私的基因', '理查德·道金斯', '中信出版社', '科普', '演化,生物学,经典', '9787508674438', 464, 68.0, 4.4, 3392, 4114, 4, '从基因的视角重新理解演化与利他行为，改变一代人生物学观念的著作。', '', 'local', 1, NOW(), NOW()),
  (35, '费曼物理学讲义', '理查德·费曼', '上海科学技术出版社', '科普', '物理,大师,教材', '9787547823510', 560, 98.0, 4.6, 3680, 4326, 5, '物理学最好的入门课：一个好奇的灵魂把世界讲得妙趣横生。', '', 'local', 1, NOW(), NOW()),
  (36, '原则', '瑞·达利欧', '中信出版社', '管理', '决策,进化,领导力', '9787508684031', 576, 98.0, 4.2, 3728, 3972, 2, '桥水基金创始人的生活与工作原则：极度求真、极度透明、用算法化决策应对不确定性。', '', 'local', 1, NOW(), NOW()),
  (37, '卓有成效的管理者', '彼得·德鲁克', '机械工业出版社', '管理', '经典,自我管理,组织', '9787111259498', 208, 39.0, 4.4, 2624, 4029, 2, '管理的本质是实践：时间管理、贡献导向、用人所长，德鲁克的奠基之作。', '', 'local', 1, NOW(), NOW()),
  (38, '从优秀到卓越', '吉姆·柯林斯', '中信出版社', '管理', '企业,战略,研究', '9787508663765', 300, 69.0, 4.1, 2900, 3789, 3, '第五级领导力与刺猬理念，用数据回答「为什么有些公司能跨越平庸」。', '', 'local', 1, NOW(), NOW()),
  (39, '苏菲的世界', '乔斯坦·贾德', '作家出版社', '哲学', '哲学史,小说,入门', '9787506380263', 467, 48.0, 4.3, 3401, 4025, 2, '一封封神秘来信串起西方哲学史，从苏格拉底到萨特，写给年轻人的哲学启蒙。', '', 'local', 1, NOW(), NOW()),
  (40, '中国哲学简史', '冯友兰', '北京大学出版社', '哲学', '哲学,中国,经典', '9787301268666', 368, 45.0, 4.4, 3104, 4082, 3, '把中国哲学各流派讲得清晰通透，了解中国人精神世界的最佳入门。', '', 'local', 1, NOW(), NOW()),
  (41, '当下的力量', '埃克哈特·托利', '中信出版社', '哲学', '灵性,正念,当下', '9787508674939', 240, 36.0, 4.1, 2720, 3769, 1, '停止与思维的认同，回到当下，摆脱焦虑的内在源头。', '', 'local', 1, NOW(), NOW()),
  (42, '正面管教', '简·尼尔森', '北京联合出版公司', '亲子教育', '教育,方法,儿童', '9787550256643', 456, 58.0, 4.3, 3368, 4022, 2, '和善而坚定：不惩罚、不娇纵地培养孩子自律与责任感的实操体系。', '', 'local', 1, NOW(), NOW()),
  (43, '如何阅读一本书', '莫提默·艾德勒', '商务印书馆', '亲子教育', '读书方法,经典,工具', '9787100040945', 384, 45.0, 4.2, 3152, 3908, 2, '基础、检视、分析、主题四层阅读法，把读书从消遣变成能力。', '', 'local', 1, NOW(), NOW());


-- 读者 2 位（统一密码：123456，pbkdf2 摘要）

INSERT INTO `app_user` (`id`, `username`, `password`, `nickname`, `avatar`, `phone`, `signature`, `role`, `status`, `profileVersion`, `profileText`, `createTime`, `updateTime`) VALUES
  (1, 'reader', 'pbkdf2_sha256$120000$92ed096d25edf9884b28175313499168$c97e9b0f146b8b66e54a9b647329b321c96a7df5d23b42adeedea1ca14efff26', '小书虫', '', '13900000001', '科幻与经济两头跑', 'reader', 1, 0, '', NOW(), NOW()),
  (2, 'alice', 'pbkdf2_sha256$120000$4e18f411a69d2fe28e634ffceb54b2d4$040ac9fced4679566b916e7e71ab7d9b03d3b7bccaa5810ff41d6739e415c4d6', 'Alice', '', '13900000002', '偏爱历史与心理', 'reader', 1, 0, '', NOW(), NOW());


-- 书架记录 16 条

INSERT INTO `book_shelf` (`id`, `userId`, `bookId`, `status`, `rating`, `progress`, `comment`, `createTime`, `updateTime`) VALUES
  (1, 1, 1, 'read', 5.0, 100, '宇宙社会学的震撼，值得反复读。', DATE_SUB(NOW(), INTERVAL 40 DAY), DATE_SUB(NOW(), INTERVAL 40 DAY)),
  (2, 1, 2, 'read', 4.5, 100, '把物理浪漫到了极致。', DATE_SUB(NOW(), INTERVAL 30 DAY), DATE_SUB(NOW(), INTERVAL 30 DAY)),
  (3, 1, 3, 'reading', 4.5, 60, '短篇更有想象力。', DATE_SUB(NOW(), INTERVAL 10 DAY), DATE_SUB(NOW(), INTERVAL 10 DAY)),
  (4, 1, 20, 'read', 4.5, 100, '零基础友好，例子很密。', DATE_SUB(NOW(), INTERVAL 20 DAY), DATE_SUB(NOW(), INTERVAL 20 DAY)),
  (5, 1, 22, 'reading', 4.8, 35, '理解政策的好书。', DATE_SUB(NOW(), INTERVAL 6 DAY), DATE_SUB(NOW(), INTERVAL 6 DAY)),
  (6, 1, 13, 'want', 0, 0, '', DATE_SUB(NOW(), INTERVAL 3 DAY), DATE_SUB(NOW(), INTERVAL 3 DAY)),
  (7, 1, 27, 'read', 4.0, 100, '方法论清晰，实操性强。', DATE_SUB(NOW(), INTERVAL 15 DAY), DATE_SUB(NOW(), INTERVAL 15 DAY)),
  (8, 1, 30, 'reading', 4.8, 25, 'DDIA 常读常新。', DATE_SUB(NOW(), INTERVAL 8 DAY), DATE_SUB(NOW(), INTERVAL 8 DAY)),
  (9, 2, 7, 'read', 4.5, 100, '语言华丽，人物关系要画图。', DATE_SUB(NOW(), INTERVAL 50 DAY), DATE_SUB(NOW(), INTERVAL 50 DAY)),
  (10, 2, 14, 'read', 4.8, 100, '大历史观，读完对制度有感觉。', DATE_SUB(NOW(), INTERVAL 45 DAY), DATE_SUB(NOW(), INTERVAL 45 DAY)),
  (11, 2, 15, 'reading', 4.5, 55, '笑着看历史。', DATE_SUB(NOW(), INTERVAL 12 DAY), DATE_SUB(NOW(), INTERVAL 12 DAY)),
  (12, 2, 23, 'read', 4.2, 100, '四步法当天就用上了。', DATE_SUB(NOW(), INTERVAL 25 DAY), DATE_SUB(NOW(), INTERVAL 25 DAY)),
  (13, 2, 24, 'want', 0, 0, '', DATE_SUB(NOW(), INTERVAL 5 DAY), DATE_SUB(NOW(), INTERVAL 5 DAY)),
  (14, 2, 19, 'want', 0, 0, '', DATE_SUB(NOW(), INTERVAL 4 DAY), DATE_SUB(NOW(), INTERVAL 4 DAY)),
  (15, 2, 6, 'read', 4.6, 100, '教育改变命运的注脚。', DATE_SUB(NOW(), INTERVAL 18 DAY), DATE_SUB(NOW(), INTERVAL 18 DAY)),
  (16, 2, 39, 'reading', 4.0, 30, '哲学史入门。', DATE_SUB(NOW(), INTERVAL 7 DAY), DATE_SUB(NOW(), INTERVAL 7 DAY));


-- 系统公告 5 条

INSERT INTO `sys_notice` (`id`, `title`, `content`, `type`, `top`, `status`, `views`, `publisher`, `createTime`, `updateTime`) VALUES
  (1, '系统上线：多 Agent 图书推荐与阅读规划', '画像分析、检索推荐、阅读规划、多模态识图 4 个专家 Agent 已上线，由 Supervisor 统一调度。未配置大模型 Key 时自动降级为本地规则引擎 + 本地向量检索，全部功能照常可用。', '公告', 1, 1, 56, 'admin', DATE_SUB(NOW(), INTERVAL 8 DAY), DATE_SUB(NOW(), INTERVAL 8 DAY)),
  (2, '拍照搜书功能开放', '在门户端「拍照搜书」上传图书封面，视觉模型会识别书名与作者并回查书库；未配置视觉模型时由 Pillow 分析尺寸与主色调给出弱标签。', '功能', 1, 1, 35, 'admin', DATE_SUB(NOW(), INTERVAL 5 DAY), DATE_SUB(NOW(), INTERVAL 5 DAY)),
  (3, '阅读计划支持每日打卡', '说一句「两周读完这 3 本书」即可自动生成逐日任务，在我的计划中逐条打卡，进度自动汇总。', '功能', 0, 1, 28, 'admin', DATE_SUB(NOW(), INTERVAL 4 DAY), DATE_SUB(NOW(), INTERVAL 4 DAY)),
  (4, '管理端封面抓取上线', '图书管理页可一键抓取网络真实封面（豆瓣 / OpenLibrary / Google），并发 3、每本间隔 0.2s、失败自动重试，进度可查。', '运维', 0, 1, 21, 'admin', DATE_SUB(NOW(), INTERVAL 3 DAY), DATE_SUB(NOW(), INTERVAL 3 DAY)),
  (5, '书籍征集', '你最想读但书库里还没有的书，可在门户端 AI 助手里直接提问，系统会联网（OpenLibrary）兜底检索并反馈给运营。', '活动', 0, 1, 14, 'admin', DATE_SUB(NOW(), INTERVAL 2 DAY), DATE_SUB(NOW(), INTERVAL 2 DAY));


-- 大模型配置 7 项（全部留空 = 读 fastapi-app/.env 或环境变量；此处填值仅代表管理端显式覆盖，优先级最高）

INSERT INTO `llm_config` (`id`, `key`, `value`, `remark`, `secret`, `editable`, `createTime`, `updateTime`) VALUES
  (1, 'apiKey', '', '大模型 API Key，留空且 .env 也未配则全局降级为本地规则引擎', 1, 1, NOW(), NOW()),
  (2, 'baseUrl', '', 'OpenAI 协议地址，兼容各家；留空则用 .env 的 LLM_BASE_URL', 0, 1, NOW(), NOW()),
  (3, 'chatModel', '', '对话模型名；留空则用 .env 的 LLM_CHAT_MODEL', 0, 1, NOW(), NOW()),
  (4, 'visionModel', '', '视觉模型（如 qwen-vl-max），留空则用 PIL 本地分析', 0, 1, NOW(), NOW()),
  (5, 'embedModel', '', '向量模型名；留空则用 .env 的 LLM_EMBED_MODEL', 0, 1, NOW(), NOW()),
  (6, 'temperature', '', '采样温度；留空则用 .env 的 LLM_TEMPERATURE', 0, 1, NOW(), NOW()),
  (7, 'timeout', '', '请求超时（秒）；留空则用 .env 的 LLM_TIMEOUT', 0, 1, NOW(), NOW());


-- Prompt 模板 6 个（管理端可在线编辑并热生效）

INSERT INTO `prompt_template` (`id`, `pkey`, `name`, `node`, `content`, `enabled`, `remark`, `createTime`, `updateTime`) VALUES
  (1, 'intent_route', '意图路由 · Supervisor', 'supervisor', '你是图书推荐系统的总调度 Supervisor。根据用户问题、对话历史和已执行的节点，决定下一步。\n可选节点：profile(画像分析)、retriever(检索推荐)、planner(阅读规划)、multimodal(拍照识图)、FINISH(结束并交给 Reviewer 汇总)。\n规则：每个节点最多执行一次；已完成 {done}；图片输入必须走 multimodal；涉及“计划/打卡/安排”走 planner；需要个性化时先 profile 再 retriever。\n用户问题：{query}\n最近对话：{history}\n输出 JSON：{"intent":"recommend|plan|image_search|chat|profile","next":"节点名或 FINISH","reason":"一句话理由"}', 1, '决定下一个执行的专家 Agent，或结束调度', NOW(), NOW()),
  (2, 'profile_analyze', '画像分析 · ProfileAgent', 'profile', '你是阅读画像分析师。基于读者书架记录与长期记忆，提炼阅读偏好。\n统计摘要：{stats}\n长期记忆：{memory}\n读者自述：{query}\n输出 JSON：{"categories":["分类"],"tags":["标签"],"avgRating":4.2,"style":"一句话风格描述","reason":"推荐取向说明"}', 1, '从书架与记忆推断阅读偏好', NOW(), NOW()),
  (3, 'recommend_rank', '推荐重排 · RetrieverAgent', 'retriever', '你是选书顾问。候选书目（含初评分）：{candidates}\n读者画像：{profile}\n用户问题：{query}\n请挑出最合适的 {top_k} 本，优先贴合画像与问题，避免同一作者重复。只能使用候选中的 bookId。\n输出 JSON：{"books":[{"bookId":1,"reason":"25字内个性化理由"}]}，按推荐度排序。', 1, '对候选书做二次重排并给出理由', NOW(), NOW()),
  (4, 'plan_generate', '阅读规划 · PlannerAgent', 'planner', '你是阅读规划师。按约 1 页/分钟把书目拆成逐日任务，聚焦不超过 {max_books} 本，天数范围 [{min_days},{max_days}]。\n用户目标：{query}\n书目信息：{books}\n解析到的约束：{hints}\n输出 JSON：{"name":"计划名","dailyMinutes":40,"tasks":[{"dayIndex":1,"date":"YYYY-MM-DD","bookId":1,"pages":30,"minutes":30,"task":"读《书名》30页并做笔记"}]}', 1, '把目标拆成逐日任务', NOW(), NOW()),
  (5, 'image_recognize', '拍照识图 · MultimodalAgent', 'multimodal', '你是图书识别助手。看图中的图书封面/书脊，识别书名、作者、出版社、类别。不确定的字段留空，不要编造。\n输出 JSON：{"title":"","author":"","publisher":"","category":"","keywords":["用于检索的关键词"],"confidence":0.0,"desc":"画面描述"}', 1, '视觉模型识别封面', NOW(), NOW()),
  (6, 'answer_summary', '结果汇总 · Reviewer', 'reviewer', '你是 reviewer，负责把专家 Agent 的中间结果汇总成给读者的最终回答。\n用户问题：{query}\n意图：{intent}\n画像：{profile}\n候选书目：{books}\n阅读计划：{plan}\n识图结果：{image}\n对话历史：{history}\n要求：Markdown 输出，先结论后理由；书目用列表给出「书名 — 作者：一句话理由」；不要虚构库里没有的书；总字数 300 字以内。', 1, '汇总各专家产出，生成最终回答', NOW(), NOW());


-- 阅读计划 / 逐日任务 / 对话 / 轨迹 / 记忆 由运行时产生，无需种子

SET FOREIGN_KEY_CHECKS = 1;
