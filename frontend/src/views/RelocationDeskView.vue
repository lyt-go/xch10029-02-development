<template>
  <section class="page desk-page" data-module="relocation-desk">
    <header class="page-head">
      <div>
        <h2>分户到达与搬迁缺口交班台</h2>
        <p class="page-desc">
          围绕隐患点 {{ HAZARD }} 的两个安置批次（AZ-25002-01→MV-393、AZ-25002-02→MV-394），
          提供分户到达视图、搬迁缺口清册、转站办理、SH-824 交班签收、补签回查与两本账核对。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/relocate_record">返回搬迁档案列表</RouterLink>
        <button class="btn" data-testid="desk-refresh" type="button" :disabled="loading" @click="bootstrap">
          {{ loading ? '刷新中…' : '刷新工作台' }}
        </button>
      </div>
    </header>

    <p v-if="errorMessage" class="error-text desk-banner" role="alert" data-testid="desk-error">{{ errorMessage }}</p>
    <p v-if="notice" class="desk-notice" role="status" data-testid="desk-notice">{{ notice }}</p>

    <!-- 全局到达分类计数 -->
    <div class="stat-row" data-testid="desk-stats">
      <article class="stat-card">
        <span class="stat-label">分配记录</span>
        <strong class="stat-value">{{ sum.总户数 ?? '—' }}户 / {{ sum.总人数 ?? '—' }}人</strong>
      </article>
      <article class="stat-card stat-arrived">
        <span class="stat-label">已到达签收（应急安置口径）</span>
        <strong class="stat-value">{{ sum.已到达签收?.户数 ?? '—' }}户 / {{ sum.已到达签收?.人数 ?? '—' }}人</strong>
      </article>
      <article class="stat-card stat-transit">
        <span class="stat-label">在途未签收（含转站）</span>
        <strong class="stat-value">{{ sum.在途未签收合计?.户数 ?? '—' }}户 / {{ sum.在途未签收合计?.人数 ?? '—' }}人</strong>
      </article>
      <article class="stat-card stat-pending">
        <span class="stat-label">去向待核（HH-725）</span>
        <strong class="stat-value">{{ sum.去向待核?.户数 ?? '—' }}户 / {{ sum.去向待核?.人数 ?? '—' }}人</strong>
      </article>
      <article class="stat-card stat-closed">
        <span class="stat-label">已解决待结清（HH-734）</span>
        <strong class="stat-value">{{ sum.已解决待结清?.户数 ?? '—' }}户 / {{ sum.已解决待结清?.人数 ?? '—' }}人</strong>
      </article>
    </div>

    <!-- ① 分户到达视图（按安置批次） -->
    <section class="panel" data-testid="arrival-panel">
      <div class="panel-head">
        <h3>① 分户到达视图（按安置批次）</h3>
        <div class="tabs" role="tablist" data-testid="batch-tabs">
          <button
            v-for="tab in batchTabs"
            :key="tab.key"
            type="button"
            class="tab"
            :class="{ active: activeBatch === tab.key }"
            :data-testid="`batch-tab-${tab.key}`"
            @click="selectBatch(tab.key)"
          >
            {{ tab.label }}
          </button>
        </div>
      </div>
      <p class="panel-hint">
        每个批次只展示凭本批安置记录分配的家庭；同隐患点另一批次的家庭不在本视图签收范围。
        当前：{{ arrival?.批次 ? `${arrival.批次.批次编号}（分配 ${arrival.批次.分配站点} / ${arrival.批次.接站人}）` : '全部批次' }}
      </p>
      <div class="table-scroll">
        <table class="data-table" data-testid="arrival-table">
          <thead>
            <tr>
              <th>家庭编号</th><th>户主</th><th>人数</th><th>分配批次</th><th>分配站点</th>
              <th>当前去向</th><th>到达状态</th><th>最近签收</th><th>当前接站人</th><th>备注</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in arrival?.items ?? []" :key="row.家庭编号" :data-testid="`arrival-row-${row.家庭编号}`">
              <td><strong>{{ row.家庭编号 }}</strong></td>
              <td>{{ row.户主 }}</td>
              <td>{{ row.家庭人数 }}</td>
              <td>{{ row.分配批次 }}</td>
              <td>{{ row.分配站点 }}<span class="muted"> {{ row.分配站点名称 }}</span></td>
              <td>{{ row.当前去向站点名称 || row.当前去向站点 || '—' }}</td>
              <td><span class="badge" :class="`badge-${row.类别}`">{{ row.到达状态 }}</span></td>
              <td>{{ row.最近签收时间 || '—' }}<span v-if="row.最近签收站点" class="muted"> @{{ row.最近签收站点 }}</span></td>
              <td>{{ row.当前接站人 || '—' }}<span v-if="row.当前接站电话" class="muted"> {{ row.当前接站电话 }}</span></td>
              <td class="cell-note">{{ row.备注说明 }}</td>
            </tr>
            <tr v-if="!arrival?.items?.length">
              <td colspan="10" class="empty-state">暂无分户到达数据</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- ② 搬迁缺口清册 -->
    <section class="panel" data-testid="gap-panel">
      <div class="panel-head">
        <h3>② 搬迁缺口清册（交班人员据此知道还有哪些户没接到）</h3>
        <div class="tabs">
          <button type="button" class="tab" :class="{ active: rosterMode === 'live' }" data-testid="roster-live-tab" @click="switchRoster('live')">实时清册</button>
          <button type="button" class="tab" :class="{ active: rosterMode === 'sealed' }" data-testid="roster-sealed-tab" @click="switchRoster('sealed')">SH-824 交班封存件</button>
        </div>
      </div>
      <div class="roster-meta">
        <span class="chip" data-testid="roster-count">缺口 {{ roster?.summary?.缺口户数 ?? 0 }} 户 / {{ roster?.summary?.缺口人数 ?? 0 }} 人</span>
        <span v-for="(bucket, label) in roster?.summary?.分类 ?? {}" :key="label" class="chip chip-sub">
          {{ label }}：{{ bucket.户数 }}户/{{ bucket.人数 }}人
        </span>
        <span v-if="roster?.封存" class="chip chip-sealed">已封存 · 交接时间 {{ roster.交接时间 }}</span>
        <span v-else-if="roster && roster.名册" class="muted">{{ roster.名册 }} · 生成 {{ roster.生成时间 || '—' }}</span>
      </div>
      <div class="table-scroll">
        <table class="data-table" data-testid="gap-table">
          <thead>
            <tr>
              <th>家庭编号</th><th>户主</th><th>人数</th><th>分配批次</th><th>原分配站</th>
              <th>当前去向</th><th>缺口类别</th><th>负责接站人</th><th>缺口说明</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in roster?.items ?? []" :key="row.家庭编号" :data-testid="`gap-row-${row.家庭编号}`">
              <td><strong>{{ row.家庭编号 }}</strong></td>
              <td>{{ row.户主 }}</td>
              <td>{{ row.家庭人数 }}</td>
              <td>{{ row.分配批次 }}</td>
              <td>{{ row.分配站点 }}</td>
              <td>{{ row.当前去向站点名称 || row.当前去向站点 || '—' }}</td>
              <td><span class="badge" :class="`badge-${row.类别}`">{{ row.缺口类别 }}</span></td>
              <td>{{ row.当前接站人 || '—' }}</td>
              <td class="cell-note">{{ row.缺口说明 }}</td>
            </tr>
            <tr v-if="!roster?.items?.length">
              <td colspan="9" class="empty-state">清册中没有缺口家庭</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <div class="two-col">
      <!-- ③ 办理 HH-721 转站 -->
      <section class="panel" data-testid="transfer-panel">
        <div class="panel-head"><h3>③ 办理 HH-721 转站（MV-393 → MV-394）</h3></div>
        <p class="panel-hint">
          HH-721 凭 AZ-25002-01 的安置记录分配至 MV-393，在 MV-393 首站签收后出车，
          因 MV-393 渗漏临时改去 MV-394。转站全过程只算一户，办理后状态为「转站在途未签收」。
        </p>
        <div class="action-form">
          <label><span>家庭编号</span><input v-model="transferForm.家庭编号" data-testid="transfer-family" /></label>
          <label><span>转出站点</span><input v-model="transferForm.转出站点" data-testid="transfer-from" /></label>
          <label><span>转入站点</span><input v-model="transferForm.转入站点" data-testid="transfer-to" /></label>
          <label><span>改道/转站时间</span><input v-model="transferForm.转站时间" data-testid="transfer-time" /></label>
          <label><span>办理人</span><input v-model="transferForm.办理人" data-testid="transfer-operator" /></label>
          <div class="form-actions">
            <button class="btn primary" type="button" data-testid="btn-transfer-hh721"
              :disabled="busy === 'transfer'" @click="doTransfer">
              {{ busy === 'transfer' ? '办理中…' : '办理一次转站' }}
            </button>
          </div>
        </div>
      </section>

      <!-- ④ 家庭编号关联查询 -->
      <section class="panel" data-testid="link-panel">
        <div class="panel-head"><h3>④ 出发清册 × 接班工作台（按家庭编号关联）</h3></div>
        <div class="link-search">
          <input v-model="linkCode" data-testid="family-link-input" placeholder="输入家庭编号，如 HH-721" />
          <button class="btn primary" type="button" data-testid="btn-family-link" :disabled="busy === 'link'" @click="loadLink">
            查询关联
          </button>
        </div>
        <template v-if="link">
          <dl class="kv-grid">
            <dt>出发清册·分配批次</dt><dd>{{ link.出发清册?.分配批次 }}（{{ link.出发清册?.分配站点 }} / {{ link.出发清册?.分配站点名称 }}）</dd>
            <dt>出发时间/车次</dt><dd>{{ link.出发清册?.出发时间 }} · {{ link.出发清册?.出发车次 }}</dd>
            <dt>接班工作台</dt>
            <dd>
              {{ link.接班工作台?.交班编号 }} · {{ link.接班工作台?.交班单状态 }} · 接班人 {{ link.接班工作台?.接班人 || '待交班' }}
              <span v-if="link.接班工作台?.跟进条目" class="chip chip-sub">
                已签收：{{ link.接班工作台.跟进条目.处置 }} / 责任人 {{ link.接班工作台.跟进条目.责任人 }}
              </span>
            </dd>
            <dt>当前到达</dt><dd><span class="badge" :class="`badge-${link.当前到达?.类别}`">{{ link.当前到达?.到达状态 }}</span>
              （{{ link.当前到达?.当前去向站点名称 || link.当前到达?.当前去向站点 }}）</dd>
          </dl>

          <div v-if="link.转站冲突" class="conflict-card" data-testid="conflict-card">
            <p class="conflict-title">⚠ 转站冲突：{{ link.转站冲突.冲突类型 }}</p>
            <p class="conflict-desc">{{ link.转站冲突.冲突说明 }}</p>
            <div class="conflict-grid">
              <div class="conflict-box conflict-received" data-testid="already-received">
                <h4>已经收到的去向</h4>
                <p class="conflict-code">{{ link.转站冲突.已经收到的去向.站点编号 }} {{ link.转站冲突.已经收到的去向.站点名称 }}</p>
                <p>签收人：{{ link.转站冲突.已经收到的去向.接站人 }}</p>
                <p>签收时间：{{ link.转站冲突.已经收到的去向.签收时间 }}</p>
                <p>签收人数：{{ link.转站冲突.已经收到的去向.签收人数 }} 人</p>
                <p class="muted">{{ link.转站冲突.已经收到的去向.说明 }}</p>
              </div>
              <div class="conflict-box conflict-contact" data-testid="responsible-contact">
                <h4>仍负责联系的接站人</h4>
                <p class="conflict-code">{{ link.转站冲突.仍负责联系的接站人.站点编号 }} {{ link.转站冲突.仍负责联系的接站人.站点名称 }}</p>
                <p>接站人：{{ link.转站冲突.仍负责联系的接站人.接站人 }}（{{ link.转站冲突.仍负责联系的接站人.联系电话 }}）</p>
                <p>当前签收：{{ link.转站冲突.仍负责联系的接站人.当前签收状态 }}</p>
                <p class="muted">{{ link.转站冲突.仍负责联系的接站人.职责 }}</p>
              </div>
            </div>
          </div>
          <p v-else class="muted" data-testid="no-conflict">该家庭无转站冲突。</p>
        </template>
      </section>
    </div>

    <!-- ⑤ SH-824 交班 -->
    <section class="panel" data-testid="handover-panel">
      <div class="panel-head">
        <h3>⑤ SH-824 交班：从缺口清册签收当班要跟进的家庭</h3>
        <span class="chip" :class="handover?.状态 === '已交班' ? 'chip-sealed' : 'chip-warn'" data-testid="handover-status">
          {{ handover?.状态 || '加载中' }}
        </span>
      </div>

      <template v-if="handover && handover.状态 !== '已交班'">
        <div class="handover-header-form">
          <label><span>交班人</span><input v-model="handoverForm.交班人" data-testid="handover-outgoing" /></label>
          <label><span>接班人（值班席签收人）</span><input v-model="handoverForm.接班人" data-testid="handover-successor" /></label>
          <label><span>交接时间</span><input v-model="handoverForm.交接时间" data-testid="handover-time" /></label>
          <label class="grow"><span>值班席</span><input v-model="handoverForm.值班席" data-testid="handover-seat" /></label>
        </div>
        <p class="panel-hint">下表已按实时缺口清册预填 5 户：4 户签收跟进（含 HH-721 转站在途、HH-725 去向待核），HH-734 为已解决户，须写明结清方式。办理后缺口清单与时间即刻封存。</p>
        <div class="table-scroll">
          <table class="data-table" data-testid="follow-form-table">
            <thead>
              <tr>
                <th>家庭</th><th>处置</th><th>去向 / 核实状态</th><th>责任人</th><th>接站责任人</th><th>结清方式/时间</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, idx) in followRows" :key="row.家庭编号" :data-testid="`follow-row-${row.家庭编号}`">
                <td><strong>{{ row.家庭编号 }}</strong></td>
                <td>
                  <select v-model="row.处置" :data-testid="`follow-disposition-${row.家庭编号}`">
                    <option value="签收跟进">签收跟进</option>
                    <option value="结清">结清</option>
                  </select>
                </td>
                <td>
                  <input v-model="row.去向" class="cell-input" :data-testid="`follow-destination-${row.家庭编号}`" />
                  <input v-model="row.去向核实状态" class="cell-input small" placeholder="去向核实状态（如：仍待核）" />
                </td>
                <td><input v-model="row.责任人" class="cell-input" /></td>
                <td><input v-model="row.接站责任人" class="cell-input" placeholder="接站人" /></td>
                <td>
                  <input v-model="row.结清方式" class="cell-input" placeholder="结清方式（处置=结清时必填）" />
                  <input v-model="row.结清时间" class="cell-input small" placeholder="结清时间" />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="form-actions">
          <button class="btn primary" type="button" data-testid="btn-complete-sh824" :disabled="busy === 'handover'" @click="doCompleteHandover">
            {{ busy === 'handover' ? '交班封存中…' : '办理 SH-824 交班并封存缺口清册' }}
          </button>
        </div>
      </template>

      <template v-else-if="handover">
        <div class="sealed-banner" data-testid="sealed-banner">
          🔒 SH-824 已于 {{ handover.实际交接时间 }} 由 {{ handover.交班人 }} 交给接班人
          <strong>{{ handover.接班人 }}</strong>（{{ handover.值班席 }}）。原交班缺口清册已封存，
          后续补签不会回改缺口与时间。
        </div>
        <div class="roster-meta">
          <span class="chip chip-sealed">封存缺口 {{ handover.缺口快照?.summary?.缺口户数 }} 户 / {{ handover.缺口快照?.summary?.缺口人数 }} 人</span>
          <span class="chip">签收跟进 {{ followCount }} 户 / {{ followPersons }} 人</span>
          <span class="chip chip-closed">结清 {{ closedCount }} 户 / {{ closedPersons }} 人</span>
        </div>
        <div class="table-scroll">
          <table class="data-table" data-testid="signed-list-table">
            <thead>
              <tr><th>家庭编号</th><th>户主</th><th>人数</th><th>处置</th><th>去向</th><th>核实状态</th><th>责任人</th><th>接站责任人</th><th>结清方式/时间</th><th>签收时间</th></tr>
            </thead>
            <tbody>
              <tr v-for="e in handover.跟进签收 ?? []" :key="e.家庭编号" :data-testid="`signed-row-${e.家庭编号}`">
                <td><strong>{{ e.家庭编号 }}</strong></td>
                <td>{{ e.户主 }}</td><td>{{ e.家庭人数 }}</td>
                <td><span class="badge" :class="e.处置 === '结清' ? 'badge-resolved_closed' : 'badge-in_transit'">{{ e.处置 }}</span></td>
                <td class="cell-note">{{ e.去向 }}</td>
                <td>{{ e.去向核实状态 || '—' }}</td>
                <td>{{ e.责任人 }}</td>
                <td>{{ e.接站责任人 || '—' }}</td>
                <td class="cell-note">
                  <template v-if="e.处置 === '结清'">{{ e.结清方式 }}<br /><span class="muted">{{ e.结清时间 }}</span></template>
                  <template v-else>—</template>
                </td>
                <td>{{ e.签收时间 }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </template>
    </section>

    <div class="two-col">
      <!-- ⑥ 补签到达 -->
      <section class="panel" data-testid="sign-panel">
        <div class="panel-head"><h3>⑥ 后续站点补签到达（HH-721 @ MV-394）</h3></div>
        <p class="panel-hint">交班时 HH-721 仍在转站在途、未签收；到站后由 MV-394 接站人林禾补签。补签只追加签收流水并推进实时状态。</p>
        <div class="action-form">
          <label><span>家庭编号</span><input v-model="signForm.家庭编号" data-testid="sign-family" /></label>
          <label><span>签收站点</span><input v-model="signForm.站点编号" data-testid="sign-site" /></label>
          <label><span>签收人</span><input v-model="signForm.签收人" data-testid="sign-operator" /></label>
          <label><span>实际到达时间</span><input v-model="signForm.签收时间" data-testid="sign-time" /></label>
          <div class="form-actions">
            <button class="btn primary" type="button" data-testid="btn-sign-hh721" :disabled="busy === 'sign'" @click="doSign">
              {{ busy === 'sign' ? '补签中…' : '补签 HH-721 到达' }}
            </button>
          </div>
        </div>
      </section>

      <!-- ⑦ 回查原交班记录 -->
      <section class="panel" data-testid="recheck-panel">
        <div class="panel-head">
          <h3>⑦ 补签后回查 SH-824 原交班记录</h3>
          <button class="btn" type="button" data-testid="btn-recheck" :disabled="busy === 'recheck'" @click="loadRecheck">回查原交班记录</button>
        </div>
        <template v-if="recheck">
          <p class="recheck-hash" :class="{ ok: recheck.快照哈希一致 }" data-testid="recheck-hash">
            快照哈希校验：{{ recheck.快照哈希一致 ? '一致，原交班记录未被改写' : '不一致！' }}
            <span class="muted">（{{ recheck.原交班记录?.快照哈希?.slice(0, 16) }}…）</span>
          </p>
          <div class="table-scroll">
            <table class="data-table" data-testid="recheck-table">
              <thead>
                <tr><th>家庭</th><th>交班时缺口类别/时间</th><th>当前类别/签收时间</th><th>原记录</th></tr>
              </thead>
              <tbody>
                <tr v-for="c in recheck.逐项比对 ?? []" :key="c.家庭编号" :data-testid="`recheck-row-${c.家庭编号}`">
                  <td><strong>{{ c.家庭编号 }}</strong></td>
                  <td>{{ c.交班时缺口类别 }}<br /><span class="muted">{{ c.交班时缺口登记时间 }}</span></td>
                  <td><span class="badge" :class="`badge-${categoryKey(c.当前类别)}`">{{ c.当前类别 }}</span><br /><span class="muted">{{ c.当前签收时间 || '—' }}</span></td>
                  <td><span :class="c.原交班记录是否被改写 ? 'text-danger' : 'text-ok'">{{ c.原交班记录是否被改写 ? '已改写' : '保持封存' }}</span></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p class="panel-hint">{{ recheck.结论 }}</p>
        </template>
        <p v-else class="muted">办理交班并补签后，点击按钮查看封存件与实时件的逐项比对。</p>
      </section>
    </div>

    <!-- ⑧ 两本账核对 -->
    <section class="panel" data-testid="reconcile-panel">
      <div class="panel-head">
        <h3>⑧ 分别核对：应急安置人数 与 值班席实际接走名单</h3>
        <button class="btn primary" type="button" data-testid="btn-reconcile" :disabled="busy === 'reconcile'" @click="loadReconcile">
          {{ busy === 'reconcile' ? '核对中…' : '执行两本账核对' }}
        </button>
      </div>
      <template v-if="reconcileData">
        <div class="ledger-grid">
          <div class="ledger" data-testid="emergency-ledger">
            <h4>应急安置人数账（按家庭编号去重，转站只算一户）</h4>
            <div class="roster-meta">
              <span class="chip">分配 {{ em.分配记录合计?.户数 }}户/{{ em.分配记录合计?.人数 }}人</span>
              <span class="chip chip-arrived">已到达签收 {{ em.已到达签收_应急安置人数?.户数 }}户/{{ em.已到达签收_应急安置人数?.人数 }}人</span>
              <span class="chip chip-sub">在途 {{ em['转站在途未签收']?.户数 + em['普通在途未签收']?.户数 }}户/{{ em['转站在途未签收']?.人数 + em['普通在途未签收']?.人数 }}人</span>
              <span class="chip chip-pending">待核 {{ em.去向待核?.户数 }}户/{{ em.去向待核?.人数 }}人</span>
              <span class="chip chip-closed">投亲结清 {{ em.已解决投亲结清?.户数 }}户/{{ em.已解决投亲结清?.人数 }}人</span>
            </div>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>已签收家庭</th><th>人数</th><th>签收站点</th><th>签收时间</th></tr></thead>
                <tbody>
                  <tr v-for="f in em.已到达签收_应急安置人数?.家庭 ?? []" :key="f.家庭编号">
                    <td>{{ f.家庭编号 }} {{ f.户主 }}</td><td>{{ f.人数 }}</td><td>{{ f.签收站点 }}</td><td>{{ f.签收时间 }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="ledger-note">
              转站去重：{{ em.转站去重核对?.转站家庭?.join('、') }} 共 {{ em.转站去重核对?.转站户数 }}户{{ em.转站去重核对?.转站人数 }}人，
              跨站重复计数已排除。站点流水口径 {{ em.流水口径签收人次人数 }} 人（HH-721 在 MV-393/MV-394 各一条），
              按家庭去重签收 {{ em.按家庭去重签收人数 }} 人。
            </p>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>站点</th><th>接站人</th><th>流水数</th><th>去重户数</th><th>流水人数</th><th>签收家庭</th></tr></thead>
                <tbody>
                  <tr v-for="f in em.站点签收流水 ?? []" :key="f.站点编号">
                    <td>{{ f.站点编号 }} {{ f.站点名称 }}</td><td>{{ f.接站人 }}</td>
                    <td>{{ f.签收流水数 }}</td><td>{{ f['签收户数(去重)'] }}</td><td>{{ f['签收人数(流水口径)'] }}</td>
                    <td>{{ (f.签收家庭 ?? []).join('、') }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div class="ledger" data-testid="duty-ledger">
            <h4>值班席实际接走名单账（SH-824 交班签收的缺口跟进责任）</h4>
            <div class="roster-meta">
              <span class="chip chip-sealed">实际接走 {{ duty.实际接走合计?.户数 }}户/{{ duty.实际接走合计?.人数 }}人</span>
              <span class="chip chip-sub">签收跟进 {{ duty.签收跟进?.户数 }}户/{{ duty.签收跟进?.人数 }}人</span>
              <span class="chip chip-closed">已结清 {{ duty.已结清?.户数 }}户/{{ duty.已结清?.人数 }}人</span>
            </div>
            <div class="table-scroll">
              <table class="data-table">
                <thead><tr><th>家庭</th><th>人数</th><th>处置</th><th>去向/核实</th><th>责任人</th><th>结清方式</th></tr></thead>
                <tbody>
                  <tr v-for="e in duty.接走名单 ?? []" :key="e.家庭编号">
                    <td><strong>{{ e.家庭编号 }}</strong> {{ e.户主 }}</td>
                    <td>{{ e.家庭人数 }}</td>
                    <td>{{ e.处置 || e.缺口类别 }}</td>
                    <td class="cell-note">{{ e.去向 || e.当前去向站点名称 }}</td>
                    <td>{{ e.责任人 || '—' }}</td>
                    <td class="cell-note">{{ e.结清方式 || '—' }}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p class="ledger-note">{{ duty.口径说明 }}</p>
            <p class="ledger-conclusion" data-testid="reconcile-conclusion">{{ reconcileData.核对结论?.应急安置人数_去重 }}；{{ reconcileData.核对结论?.值班席实际接走 }}。{{ reconcileData.核对结论?.两账分离 }}</p>
          </div>
        </div>
      </template>
      <p v-else class="muted">点击「执行两本账核对」查看应急安置人数与值班席接走名单的分别核对结果。</p>
    </section>

    <footer class="page-foot">
      <span>数据源：/api/relocation-desk（desk_* 台账持久化于 backend/runtime/workbench.sqlite3）</span>
      <span v-if="loading">加载中…</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { deskApi, type DeskData } from '@/api/relocation-desk'

const HAZARD = 'HP-25002'
const HANDOVER_CODE = 'SH-824'

interface FollowFormRow {
  家庭编号: string
  处置: string
  去向: string
  去向核实状态: string
  责任人: string
  接站责任人: string
  联系电话: string
  结清方式: string
  结清时间: string
  备注: string
}

const loading = ref(false)
const busy = ref('')
const errorMessage = ref('')
const notice = ref('')

const overview = ref<DeskData | null>(null)
const activeBatch = ref<string>('ALL')
const arrival = ref<DeskData | null>(null)
const rosterMode = ref<'live' | 'sealed'>('live')
const roster = ref<DeskData | null>(null)
const linkCode = ref('HH-721')
const link = ref<DeskData | null>(null)
const handover = ref<DeskData | null>(null)
const recheck = ref<DeskData | null>(null)
const reconcileData = ref<DeskData | null>(null)

const transferForm = ref({
  家庭编号: 'HH-721',
  转出站点: 'MV-393',
  转入站点: 'MV-394',
  转站时间: '2026-12-04 08:50',
  办理人: '苏晚',
  备注: 'MV-393 渗漏调整，车队出 MV-393 后临时改道 MV-394，补办转站单',
})

const signForm = ref({
  家庭编号: 'HH-721',
  站点编号: 'MV-394',
  签收人: '林禾',
  签收时间: '2026-12-04 10:05',
  补签: true,
  备注: '转站后到站补签，4 人全部到场',
})

const handoverForm = ref({
  交班人: '刘工',
  接班人: '苏晚',
  值班席: '映秀 HP-25002 避让搬迁值班席',
  交接时间: '2026-12-04 09:30',
})

const followRows = ref<FollowFormRow[]>([
  { 家庭编号: 'HH-721', 处置: '签收跟进', 去向: 'MV-394 映秀中学操场（MV-393转站）', 去向核实状态: '已知去向·转站在途', 责任人: '苏晚', 接站责任人: '林禾', 联系电话: '13908373942', 结清方式: '', 结清时间: '', 备注: '盯紧转站车，到站即补签' },
  { 家庭编号: 'HH-724', 处置: '签收跟进', 去向: 'MV-393 映秀镇文体中心', 去向核实状态: '车队在途', 责任人: '苏晚', 接站责任人: '赵启明', 联系电话: '13908373931', 结清方式: '', 结清时间: '', 备注: '' },
  { 家庭编号: 'HH-725', 处置: '签收跟进', 去向: '疑似都江堰市灌口街道投亲靠友', 去向核实状态: '仍待核', 责任人: '邓瑶（张家坪村网格员）', 接站责任人: '', 联系电话: '', 结清方式: '', 结清时间: '', 备注: '电话未接通，下午村组上门核实' },
  { 家庭编号: 'HH-733', 处置: '签收跟进', 去向: 'MV-394 映秀中学操场', 去向核实状态: '车队在途', 责任人: '苏晚', 接站责任人: '林禾', 联系电话: '13908373942', 结清方式: '', 结清时间: '', 备注: '' },
  { 家庭编号: 'HH-734', 处置: '结清', 去向: '都江堰市灌口街道其女家中（投亲靠友）', 去向核实状态: '已双核实', 责任人: '邓瑶（渔子溪村网格员）', 接站责任人: '', 联系电话: '', 结清方式: '投亲靠友安置：电话核实+村组回执双确认，不占用 MV-394 床位，缺口户结清归档', 结清时间: '2026-12-04 09:05', 备注: '已有通话记录与村组签字回执' },
])

const batchTabs = computed(() => [
  { key: 'ALL', label: '全部批次' },
  ...(overview.value?.批次 ?? []).map((b: DeskData) => ({
    key: String(b.批次编号),
    label: `${b.批次编号}·${b.分配站点}`,
  })),
])

const sum = computed<DeskData>(() => overview.value?.到达汇总 ?? {})

const followCount = computed(() => (handover.value?.跟进签收 ?? []).filter((e: DeskData) => e.处置 === '签收跟进').length)
const followPersons = computed(() => (handover.value?.跟进签收 ?? []).filter((e: DeskData) => e.处置 === '签收跟进').reduce((n: number, e: DeskData) => n + Number(e.家庭人数 || 0), 0))
const closedCount = computed(() => (handover.value?.跟进签收 ?? []).filter((e: DeskData) => e.处置 === '结清').length)
const closedPersons = computed(() => (handover.value?.跟进签收 ?? []).filter((e: DeskData) => e.处置 === '结清').reduce((n: number, e: DeskData) => n + Number(e.家庭人数 || 0), 0))

const em = computed<DeskData>(() => reconcileData.value?.应急安置人数核对 ?? {})
const duty = computed<DeskData>(() => reconcileData.value?.值班席接走名单核对 ?? {})

function categoryKey(label: string): string {
  const map: Record<string, string> = {
    已到达签收: 'arrived',
    转站在途未签收: 'transfer_transit',
    在途未签收: 'in_transit',
    去向待核: 'pending_verify',
    已解决待结清: 'resolved_closed',
  }
  return map[label] ?? 'in_transit'
}

function flash(message: string) {
  notice.value = message
  window.setTimeout(() => {
    if (notice.value === message) notice.value = ''
  }, 6000)
}

async function loadOverview() {
  overview.value = await deskApi.overview(HAZARD)
}

async function loadArrival() {
  if (activeBatch.value === 'ALL') {
    arrival.value = await deskApi.families({ hazard_point: HAZARD })
  } else {
    arrival.value = await deskApi.batchArrivals(activeBatch.value)
  }
}

async function loadRoster() {
  roster.value = rosterMode.value === 'sealed'
    ? await deskApi.gapRoster({ handover: HANDOVER_CODE })
    : await deskApi.gapRoster({ hazard_point: HAZARD })
}

async function loadLink() {
  if (!linkCode.value.trim()) return
  link.value = await deskApi.familyLink(linkCode.value.trim())
}

async function loadHandover() {
  const payload = await deskApi.handover(HANDOVER_CODE)
  handover.value = payload.handover
}

async function loadRecheck() {
  busy.value = 'recheck'
  errorMessage.value = ''
  try {
    recheck.value = await deskApi.recheck(HANDOVER_CODE)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回查失败'
  } finally {
    busy.value = ''
  }
}

async function loadReconcile() {
  busy.value = 'reconcile'
  errorMessage.value = ''
  try {
    reconcileData.value = await deskApi.reconcile(HAZARD, HANDOVER_CODE)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对失败'
  } finally {
    busy.value = ''
  }
}

async function selectBatch(key: string) {
  activeBatch.value = key
  errorMessage.value = ''
  try {
    await loadArrival()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '分户到达视图读取失败'
  }
}

async function switchRoster(mode: 'live' | 'sealed') {
  rosterMode.value = mode
  errorMessage.value = ''
  try {
    await loadRoster()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '缺口清册读取失败'
  }
}

async function bootstrap() {
  loading.value = true
  errorMessage.value = ''
  try {
    await Promise.all([loadOverview(), loadArrival(), loadRoster(), loadLink(), loadHandover()])
    // 若 SH-824 已封存（例如验收脚本已办理），直接带出回查与两本账结果
    if (handover.value?.状态 === '已交班') {
      await Promise.all([loadRecheck(), loadReconcile()])
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '工作台数据加载失败'
  } finally {
    loading.value = false
  }
}

async function refreshAfterAction(message: string) {
  await Promise.all([loadOverview(), loadArrival(), loadRoster(), loadLink(), loadHandover()])
  if (handover.value?.状态 === '已交班') {
    await Promise.all([loadRecheck(), loadReconcile()])
  }
  flash(message)
}

async function doTransfer() {
  busy.value = 'transfer'
  errorMessage.value = ''
  try {
    const result = await deskApi.transfer({ ...transferForm.value })
    if (result.ok === false) throw new Error(result.message || '转站办理被拒绝')
    await refreshAfterAction(result.message || '转站已办理')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '转站办理失败'
  } finally {
    busy.value = ''
  }
}

async function doSign() {
  busy.value = 'sign'
  errorMessage.value = ''
  try {
    const result = await deskApi.signArrival(signForm.value.家庭编号, { ...signForm.value })
    if (result.ok === false) throw new Error(result.message || '补签被拒绝')
    await refreshAfterAction(result.message || '到达补签已登记')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '补签失败'
  } finally {
    busy.value = ''
  }
}

async function doCompleteHandover() {
  if (!handoverForm.value.接班人.trim()) {
    errorMessage.value = '办理交班必须填写接班人'
    return
  }
  busy.value = 'handover'
  errorMessage.value = ''
  try {
    const result = await deskApi.completeHandover(HANDOVER_CODE, {
      ...handoverForm.value,
      跟进条目: followRows.value.map((row) => ({ ...row })),
    })
    if (result.ok === false) throw new Error(result.message || '交班办理失败')
    await refreshAfterAction(result.message || 'SH-824 交班完成')
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '交班办理失败'
  } finally {
    busy.value = ''
  }
}

onMounted(bootstrap)
</script>

<style scoped>
.desk-page { --desk-green: #175849; }
.panel { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; margin: 16px 0; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.panel-head h3 { margin: 0; font-size: 17px; color: #234036; }
.panel-hint { color: var(--muted); font-size: 12.5px; line-height: 1.7; margin: 8px 0 12px; }
.muted { color: var(--muted); font-size: 12px; }
.desk-banner { background: #fef3f2; border: 1px solid #fecdca; color: #b42318; padding: 10px 14px; border-radius: 8px; font-size: 13px; }
.desk-notice { background: #ecfdf3; border: 1px solid #abefc6; color: #067647; padding: 10px 14px; border-radius: 8px; font-size: 13px; }
.tabs { display: flex; gap: 6px; flex-wrap: wrap; }
.tab { min-height: 34px; padding: 4px 12px; font-size: 12.5px; border-radius: 999px; border: 1px solid var(--border); background: #fff; cursor: pointer; color: #475569; }
.tab.active { background: var(--desk-green); border-color: var(--desk-green); color: #fff; font-weight: 700; }
.roster-meta { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 10px 0; }
.chip { display: inline-flex; align-items: center; gap: 4px; background: #eef2f7; border: 1px solid var(--border); border-radius: 999px; padding: 3px 10px; font-size: 12px; color: #334155; }
.chip-sub { background: #f1f5f9; }
.chip-sealed { background: #e6f4ea; border-color: #b7dfc2; color: #166534; font-weight: 700; }
.chip-warn { background: #fff7ed; border-color: #fed7aa; color: #9a3412; font-weight: 700; }
.chip-arrived { background: #e7f6ec; border-color: #b7dfc2; color: #166534; }
.chip-pending { background: #fef9c3; border-color: #fde68a; color: #854d0e; }
.chip-closed { background: #e0e7ff; border-color: #c7d2fe; color: #3730a3; }
.badge { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 12px; white-space: nowrap; }
.badge-arrived { background: #dcfce7; color: #166534; }
.badge-transfer_transit { background: #ffedd5; color: #9a3412; }
.badge-in_transit { background: #e0f2fe; color: #075985; }
.badge-pending_verify { background: #fef9c3; color: #854d0e; }
.badge-resolved_closed { background: #e0e7ff; color: #3730a3; }
.cell-note { min-width: 16em; font-size: 12px; color: #475569; line-height: 1.5; }
.two-col { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; align-items: start; }
@media (max-width: 1100px) { .two-col { grid-template-columns: 1fr; } }
.action-form, .handover-header-form { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end; }
.action-form label, .handover-header-form label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted); flex: 1 1 150px; }
.action-form input, .handover-header-form input, .link-search input { border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; font-size: 13px; min-width: 0; width: 100%; }
.form-actions { width: 100%; display: flex; justify-content: flex-end; margin-top: 4px; }
.link-search { display: flex; gap: 8px; margin-bottom: 12px; }
.link-search input { flex: 1; }
.kv-grid { display: grid; grid-template-columns: 130px 1fr; gap: 8px 12px; margin: 0 0 12px; font-size: 13px; }
.kv-grid dt { color: var(--muted); }
.kv-grid dd { margin: 0; }
.conflict-card { border: 1px solid #f0c98a; background: #fffaf2; border-radius: 10px; padding: 12px 14px; margin-top: 8px; }
.conflict-title { font-weight: 700; color: #9a3412; margin: 0 0 6px; }
.conflict-desc { font-size: 12.5px; line-height: 1.7; color: #7c2d12; margin: 0 0 10px; }
.conflict-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
@media (max-width: 720px) { .conflict-grid { grid-template-columns: 1fr; } .kv-grid { grid-template-columns: 1fr; } .kv-grid dt { margin-top: 4px; } }
.conflict-box { border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.7; }
.conflict-box h4 { margin: 0 0 6px; font-size: 13.5px; }
.conflict-box p { margin: 2px 0; }
.conflict-received { background: #e7f6ec; border: 1px solid #b7dfc2; }
.conflict-received h4 { color: #166534; }
.conflict-contact { background: #e8f1fd; border: 1px solid #b9d4f5; }
.conflict-contact h4 { color: #1d4ed8; }
.conflict-code { font-weight: 700; font-size: 14px !important; }
.cell-input { width: 100%; min-width: 9em; border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; font: inherit; font-size: 12.5px; margin-bottom: 4px; }
.cell-input.small { font-size: 12px; }
select.cell-input, td select { border: 1px solid var(--border); border-radius: 6px; padding: 6px; font: inherit; font-size: 12.5px; background: #fff; }
.sealed-banner { background: #e6f4ea; border: 1px solid #b7dfc2; color: #166534; border-radius: 8px; padding: 12px 14px; font-size: 13.5px; line-height: 1.7; margin-bottom: 10px; }
.recheck-hash { font-size: 13px; margin: 8px 0; }
.recheck-hash.ok { color: #166534; font-weight: 700; }
.text-ok { color: #166534; font-weight: 700; }
.text-danger { color: #b42318; font-weight: 700; }
.ledger-grid { display: grid; grid-template-columns: 1.2fr 1fr; gap: 16px; align-items: start; }
@media (max-width: 1100px) { .ledger-grid { grid-template-columns: 1fr; } }
.ledger { border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px; background: #fcfdfc; }
.ledger h4 { margin: 0 0 10px; font-size: 15px; color: #234036; }
.ledger-note { font-size: 12.5px; color: #475569; line-height: 1.7; background: #f6f8fb; border-radius: 8px; padding: 8px 10px; margin: 10px 0 0; }
.ledger-conclusion { font-size: 13px; color: #234036; font-weight: 600; line-height: 1.8; margin: 10px 0 0; }
</style>
