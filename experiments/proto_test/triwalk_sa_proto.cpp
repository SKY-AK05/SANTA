#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <random>
#include <sstream>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using Int = long long;
using BigInt = __int128;

static inline bool safe_op(char op, Int a, Int b, Int limit, Int &out) {
    if (a <= 0 || b <= 0) return false;
    BigInt res = 0;
    if (op == '+') res = BigInt(a) + BigInt(b);
    else if (op == '-') { if (a <= b) return false; res = BigInt(a) - BigInt(b); }
    else if (op == '*') res = BigInt(a) * BigInt(b);
    else if (op == '/') { if (b == 0 || a % b != 0) return false; res = BigInt(a) / BigInt(b); }
    else return false;
    if (res <= 0 || res > BigInt(limit)) return false;
    out = Int(res);
    return true;
}

struct OpNode { char op; Int val, a, b; };

static unordered_map<Int, OpNode> prune_dead(
    const unordered_set<Int> &sset,
    const vector<Int> &targets,
    const unordered_map<Int, OpNode> &defs
) {
    unordered_set<Int> keep;
    vector<Int> stk(targets.begin(), targets.end());
    while (!stk.empty()) {
        Int v = stk.back(); stk.pop_back();
        if (sset.count(v) || keep.count(v)) continue;
        auto it = defs.find(v);
        if (it == defs.end()) continue;
        keep.insert(v);
        stk.push_back(it->second.a);
        stk.push_back(it->second.b);
    }
    unordered_map<Int, OpNode> out;
    out.reserve(keep.size() * 2 + 4);
    for (Int v : keep) out[v] = defs.at(v);
    return out;
}

static int belady_order_ops(
    const unordered_set<Int> &sset,
    const unordered_map<Int, OpNode> &defs,
    const vector<Int> &seq,
    int max_regs
) {
    if (seq.empty()) return 0;
    int n = int(seq.size());
    unordered_map<Int, vector<int>> uses;
    uses.reserve(defs.size() * 2 + 16);
    for (int i = 0; i < n; ++i) {
        auto it = defs.find(seq[i]);
        if (it == defs.end()) return 1000000;
        uses[it->second.a].push_back(i);
        if (it->second.b != it->second.a) uses[it->second.b].push_back(i);
    }
    unordered_map<Int, int> regs;
    regs.reserve(max_regs + 8);
    vector<int> free_regs;
    int next_r = 0;
    for (Int sv : sset) {
        if (next_r >= max_regs) return 1000000;
        regs[sv] = next_r++;
    }
    for (int r = max_regs - 1; r >= next_r; --r) free_regs.push_back(r);

    auto next_use = [&](Int val, int ci) -> int {
        auto it = uses.find(val);
        if (it == uses.end()) return 1000000000;
        const auto &u = it->second;
        auto p = lower_bound(u.begin(), u.end(), ci);
        return (p == u.end()) ? 1000000000 : *p;
    };

    auto evict = [&](int ci, const vector<int> &forb) -> int {
        int best_dead = -1, best_nu = -1;
        Int best_rv = -1;
        for (const auto &kv : regs) {
            if (sset.count(kv.first)) continue;
            bool blocked = false;
            for (int f : forb) if (kv.second == f) { blocked = true; break; }
            if (blocked) continue;
            int nu = next_use(kv.first, ci);
            int dead = (nu == 1000000000) ? 1 : 0;
            if (dead > best_dead || (dead == best_dead && nu > best_nu)) {
                best_dead = dead; best_nu = nu; best_rv = kv.first;
            }
        }
        if (best_rv == -1) return -1;
        int r = regs[best_rv];
        regs.erase(best_rv);
        return r;
    };

    int ops = 0;
    auto ensure_reg = [&](auto &self, Int val, int ci, vector<int> &locked, int depth) -> int {
        auto it = regs.find(val);
        if (it != regs.end()) return it->second;
        if (depth > 48 || sset.count(val)) return -1;
        auto dit = defs.find(val);
        if (dit == defs.end()) return -1;
        int ra = self(self, dit->second.a, ci, locked, depth + 1);
        if (ra < 0) return -1;
        locked.push_back(ra);
        int rb = self(self, dit->second.b, ci, locked, depth + 1);
        locked.pop_back();
        if (rb < 0) return -1;
        int dst = -1;
        if (!free_regs.empty()) {
            dst = free_regs.back(); free_regs.pop_back();
        } else {
            vector<int> forb = locked;
            forb.push_back(ra); forb.push_back(rb);
            dst = evict(ci, forb);
            if (dst < 0) return -1;
        }
        ops++;
        if (ops > 2000) return -1;
        regs[val] = dst;
        return dst;
    };

    vector<int> locked;
    for (int i = 0; i < n; ++i) {
        Int v = seq[i];
        if (!regs.count(v)) {
            locked.clear();
            if (ensure_reg(ensure_reg, v, i, locked, 0) < 0) return 1000000;
        }
        const auto &nd = defs.at(v);
        Int cand_free[3] = {nd.a, nd.b, v};
        for (int k = 0; k < 3; ++k) {
            Int ov = cand_free[k];
            if (k == 1 && ov == nd.a) continue;
            if (k == 2 && (ov == nd.a || ov == nd.b)) continue;
            if (!sset.count(ov) && regs.count(ov) && next_use(ov, i + 1) == 1000000000) {
                free_regs.push_back(regs[ov]);
                regs.erase(ov);
            }
        }
    }
    return ops;
}

static int fast_belady_ops(
    const unordered_set<Int> &sset,
    const vector<Int> &targets,
    const unordered_map<Int, OpNode> &defs,
    int max_regs = 48
) {
    unordered_map<Int, int> su_w;
    unordered_set<Int> vis_w;
    auto calc_w = [&](auto &self, Int v) -> int {
        if (sset.count(v) || !defs.count(v)) return 0;
        auto it = su_w.find(v);
        if (it != su_w.end()) return it->second;
        if (vis_w.count(v)) return 1;
        vis_w.insert(v);
        const auto &nd = defs.at(v);
        int wa = self(self, nd.a), wb = self(self, nd.b);
        vis_w.erase(v);
        int w = (wa == wb) ? (wa + 1) : max(wa, wb);
        su_w[v] = w;
        return w;
    };
    for (Int t : targets) calc_w(calc_w, t);

    auto make_ord = [&](const vector<Int> &tseq, bool sethi) -> vector<Int> {
        vector<Int> ord; ord.reserve(defs.size());
        unordered_map<Int, int> st;
        vector<pair<Int, bool>> stk;
        for (int i = int(tseq.size()) - 1; i >= 0; --i) stk.push_back({tseq[i], false});
        while (!stk.empty()) {
            auto [v, exp] = stk.back(); stk.pop_back();
            if (sset.count(v) || !defs.count(v)) continue;
            int s = st[v];
            if (exp) {
                if (s != 2) { st[v] = 2; ord.push_back(v); }
                continue;
            }
            if (s == 2) continue;
            if (s == 1) return {};
            st[v] = 1; stk.push_back({v, true});
            const auto &nd = defs.at(v);
            if (sethi && su_w[nd.b] > su_w[nd.a]) {
                stk.push_back({nd.a, false}); stk.push_back({nd.b, false});
            } else {
                stk.push_back({nd.b, false}); stk.push_back({nd.a, false});
            }
        }
        return ord;
    };

    vector<Int> t_su = targets;
    sort(t_su.begin(), t_su.end(), [&](Int x, Int y) { return su_w[x] > su_w[y]; });
    int best = belady_order_ops(sset, defs, make_ord(t_su, true), max_regs);
    vector<Int> t_asc = targets;
    sort(t_asc.begin(), t_asc.end());
    best = min(best, belady_order_ops(sset, defs, make_ord(t_asc, false), max_regs));
    return best;
}

static bool has_cycle(const unordered_map<Int, OpNode> &defs, const unordered_set<Int> &sset) {
    unordered_map<Int, int> vis;
    vis.reserve(defs.size() * 2 + 4);
    vector<pair<Int, int>> stk;
    for (const auto &kv : defs) {
        if (vis.count(kv.first)) continue;
        stk.push_back({kv.first, 0});
        while (!stk.empty()) {
            auto &[u, st] = stk.back();
            if (sset.count(u) || !defs.count(u)) { stk.pop_back(); continue; }
            if (st == 0) {
                int &vu = vis[u];
                if (vu == 2) { stk.pop_back(); continue; }
                if (vu == 1) return true;
                vu = 1;
                st = 1;
                const auto &nd = defs.at(u);
                stk.push_back({nd.a, 0});
                stk.push_back({nd.b, 0});
            } else {
                vis[u] = 2;
                stk.pop_back();
            }
        }
    }
    return false;
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        istringstream iss(line);
        Int limit; int ns, nt, nd, iters, seed;
        iss >> limit >> ns >> nt >> nd >> iters >> seed;
        vector<Int> starts(ns), targets(nt);
        for (int i = 0; i < ns; ++i) iss >> starts[i];
        for (int i = 0; i < nt; ++i) iss >> targets[i];
        unordered_set<Int> sset(starts.begin(), starts.end());
        unordered_map<Int, OpNode> defs;
        for (int i = 0; i < nd; ++i) {
            string ops; Int a, b, v;
            iss >> ops >> a >> b >> v;
            defs[v] = {ops[0], v, a, b};
        }
        defs = prune_dead(sset, targets, defs);
        auto best_defs = defs;
        size_t init_sz = defs.size();
        int cur_belady = fast_belady_ops(sset, targets, defs, 48);
        int best_belady = cur_belady;

        mt19937_64 rng(seed);
        auto t0 = chrono::steady_clock::now();

        // Incremental-friendly 1-op pair table rebuilt only when defs changes
        unordered_map<Int, OpNode> pair_map;
        vector<Int> cur_vec;
        unordered_set<Int> cur_pool;
        bool table_dirty = true;

        auto rebuild_table = [&]() {
            cur_pool = sset;
            for (const auto &kv : defs) cur_pool.insert(kv.first);
            cur_vec.assign(cur_pool.begin(), cur_pool.end());
            sort(cur_vec.begin(), cur_vec.end());
            pair_map.clear();
            pair_map.reserve(cur_vec.size() * cur_vec.size() / 2 + 16);
            // Prioritize smaller & medium values so pair_map stays fast (cap 180 values for O(n^2))
            vector<Int> idx_vec;
            idx_vec.reserve(min<size_t>(cur_vec.size(), 180));
            for (Int s : starts) idx_vec.push_back(s);
            for (Int v : cur_vec) if (v <= (1LL << 24) && idx_vec.size() < 150) idx_vec.push_back(v);
            for (Int v : cur_vec) if (idx_vec.size() < 180) idx_vec.push_back(v);
            sort(idx_vec.begin(), idx_vec.end());
            idx_vec.erase(unique(idx_vec.begin(), idx_vec.end()), idx_vec.end());
            for (size_t i = 0; i < idx_vec.size(); ++i) {
                Int a = idx_vec[i];
                for (size_t j = 0; j <= i; ++j) {
                    Int b = idx_vec[j], out = 0;
                    if (safe_op('+', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'+', out, a, b});
                    if (safe_op('*', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'*', out, a, b});
                    if (a > b && safe_op('-', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'-', out, a, b});
                    if (b > a && safe_op('-', b, a, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'-', out, b, a});
                    if (a > b && safe_op('/', a, b, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'/', out, a, b});
                    if (b > a && safe_op('/', b, a, limit, out) && !cur_pool.count(out)) pair_map.try_emplace(out, OpNode{'/', out, b, a});
                }
            }
            table_dirty = false;
        };

        auto try_rebuild_cone = [&](const vector<Int> &roots, double temp) -> bool {
            if (table_dirty) rebuild_table();
            // Build consumer map
            unordered_map<Int, vector<Int>> consumers;
            for (const auto &kv : defs) {
                consumers[kv.second.a].push_back(kv.first);
                if (kv.second.b != kv.second.a) consumers[kv.second.b].push_back(kv.first);
            }
            unordered_set<Int> removed;
            vector<Int> q = roots;
            for (Int r : roots) if (defs.count(r)) removed.insert(r);
            for (size_t qi = 0; qi < q.size(); ++qi) {
                Int u = q[qi];
                if (!defs.count(u)) continue;
                const auto &nd = defs.at(u);
                for (Int ch : {nd.a, nd.b}) {
                    if (sset.count(ch) || !defs.count(ch) || removed.count(ch)) continue;
                    bool ext = false;
                    for (Int p : consumers[ch]) {
                        if (!removed.count(p)) { ext = true; break; }
                    }
                    if (!ext) { removed.insert(ch); q.push_back(ch); }
                }
            }
            if (removed.empty()) return false;

            // Missing nodes: roots that have external consumers or are targets
            unordered_set<Int> tset(targets.begin(), targets.end());
            vector<Int> missing;
            for (Int u : removed) {
                bool need = tset.count(u) > 0;
                if (!need) {
                    for (Int p : consumers[u]) if (!removed.count(p)) { need = true; break; }
                }
                if (need) missing.push_back(u);
            }
            sort(missing.begin(), missing.end());

            // Live values excluding removed
            unordered_set<Int> live;
            for (Int v : cur_pool) if (!removed.count(v)) live.insert(v);
            vector<Int> live_v(live.begin(), live.end());
            sort(live_v.begin(), live_v.end());

            auto is_pair_valid = [&](const OpNode &nd) -> bool {
                return live.count(nd.a) && live.count(nd.b) && !removed.count(nd.a) && !removed.count(nd.b);
            };

            vector<OpNode> added;
            for (Int mt : missing) {
                if (live.count(mt)) continue;
                vector<OpNode> best_sol;
                size_t best_k = 99;

                // 1-op from pair_map
                auto it1 = pair_map.find(mt);
                if (it1 != pair_map.end() && is_pair_valid(it1->second)) {
                    best_sol = {it1->second};
                    best_k = 1;
                }
                // 2-op: mt = x +/- a (x in pair_map, a in live_v) or a * x
                if (best_k > 2) {
                    for (Int a : live_v) {
                        if (mt > a) {
                            auto it = pair_map.find(mt - a);
                            if (it != pair_map.end() && is_pair_valid(it->second)) {
                                best_sol = {it->second, {'+', mt, it->second.val, a}};
                                best_k = 2; break;
                            }
                        }
                        if (a > mt) {
                            auto it = pair_map.find(a - mt);
                            if (it != pair_map.end() && is_pair_valid(it->second)) {
                                best_sol = {it->second, {'-', mt, a, it->second.val}};
                                best_k = 2; break;
                            }
                        }
                        if (BigInt(mt) + BigInt(a) <= BigInt(limit)) {
                            auto it = pair_map.find(mt + a);
                            if (it != pair_map.end() && is_pair_valid(it->second)) {
                                best_sol = {it->second, {'-', mt, it->second.val, a}};
                                best_k = 2; break;
                            }
                        }
                        if (a > 1 && mt % a == 0) {
                            auto it = pair_map.find(mt / a);
                            if (it != pair_map.end() && is_pair_valid(it->second)) {
                                best_sol = {it->second, {'*', mt, it->second.val, a}};
                                best_k = 2; break;
                            }
                        }
                    }
                }
                // 3-op A * B +/- R (a in live_v, q in pair_map, r in live_v OR q in live_v, r in pair_map)
                if (best_k > 3 && removed.size() >= 2) {
                    for (Int a : live_v) {
                        if (a <= 1 || a >= mt) continue;
                        Int q = mt / a, r = mt % a;
                        if (r > 0 && live.count(r)) {
                            auto itq = pair_map.find(q);
                            if (itq != pair_map.end() && is_pair_valid(itq->second)) {
                                Int qa = q * a;
                                if (!live.count(qa)) {
                                    best_sol = {itq->second, {'*', qa, itq->second.val, a}, {'+', mt, qa, r}};
                                    best_k = 3; break;
                                }
                            }
                        }
                        if (r > 0 && live.count(q)) {
                            auto itr = pair_map.find(r);
                            if (itr != pair_map.end() && is_pair_valid(itr->second)) {
                                Int qa = q * a;
                                if (!live.count(qa)) {
                                    best_sol = {{'*', qa, q, a}, itr->second, {'+', mt, qa, itr->second.val}};
                                    best_k = 3; break;
                                }
                            }
                        }
                        Int ar = a - r;
                        if (r > 0 && ar > 0 && BigInt(q + 1) * BigInt(a) <= BigInt(limit) && live.count(q + 1)) {
                            auto itr = pair_map.find(ar);
                            if (itr != pair_map.end() && is_pair_valid(itr->second)) {
                                Int qa1 = (q + 1) * a;
                                if (!live.count(qa1)) {
                                    best_sol = {{'*', qa1, q + 1, a}, itr->second, {'-', mt, qa1, itr->second.val}};
                                    best_k = 3; break;
                                }
                            }
                        }
                    }
                }
                // 4-6 op mini backward beam when destroying a whole target cone (removed.size() >= 4)
                if (best_k > 3 && removed.size() >= 4) {
                    struct BNode { Int v; int cost, par; vector<OpNode> step_ops; };
                    vector<BNode> hist;
                    hist.push_back({mt, 0, -1, {}});
                    vector<int> front{0};
                    int best_tot = int(removed.size()) + 1;
                    vector<OpNode> beam_sol;
                    bool beam_ok = false;
                    for (int dep = 0; dep < 4 && !front.empty(); ++dep) {
                        struct CandB { Int v; int cost, par; double rank; vector<OpNode> step_ops; };
                        vector<CandB> nxt;
                        for (int p : front) {
                            Int cv = hist[p].v;
                            int cc = hist[p].cost;
                            if (cc + 1 >= best_tot) continue;
                            for (Int a : live_v) {
                                if (a <= 1 || a >= cv) continue;
                                Int q = cv / a, r = cv % a;
                                if (r == 0) {
                                    if (live.count(q)) {
                                        int tot = cc + 1;
                                        if (tot <= best_tot) {
                                            best_tot = tot; beam_ok = true;
                                            beam_sol = {{'*', cv, q, a}};
                                            for (int k = p; hist[k].par >= 0; k = hist[k].par)
                                                beam_sol.insert(beam_sol.end(), hist[k].step_ops.begin(), hist[k].step_ops.end());
                                        }
                                    } else {
                                        auto itq = pair_map.find(q);
                                        if (itq != pair_map.end() && is_pair_valid(itq->second)) {
                                            int tot = cc + 2;
                                            if (tot <= best_tot) {
                                                best_tot = tot; beam_ok = true;
                                                beam_sol = {itq->second, {'*', cv, q, a}};
                                                for (int k = p; hist[k].par >= 0; k = hist[k].par)
                                                    beam_sol.insert(beam_sol.end(), hist[k].step_ops.begin(), hist[k].step_ops.end());
                                            }
                                        } else if (cc + 2 < best_tot) {
                                            double rk = cc + 1 + 0.18 * log2(double(q));
                                            nxt.push_back({q, cc + 1, p, rk, {{'*', cv, q, a}}});
                                        }
                                    }
                                } else {
                                    Int qa = q * a;
                                    if (live.count(r) && !live.count(qa)) {
                                        if (live.count(q)) {
                                            int tot = cc + 2;
                                            if (tot <= best_tot) {
                                                best_tot = tot; beam_ok = true;
                                                beam_sol = {{'*', qa, q, a}, {'+', cv, qa, r}};
                                                for (int k = p; hist[k].par >= 0; k = hist[k].par)
                                                    beam_sol.insert(beam_sol.end(), hist[k].step_ops.begin(), hist[k].step_ops.end());
                                            }
                                        } else if (cc + 3 < best_tot) {
                                            double rk = cc + 2 + 0.18 * log2(double(q));
                                            nxt.push_back({q, cc + 2, p, rk, {{'*', qa, q, a}, {'+', cv, qa, r}}});
                                        }
                                    } else {
                                        auto itr = pair_map.find(r);
                                        if (itr != pair_map.end() && is_pair_valid(itr->second) && !live.count(qa) && cc + 4 < best_tot) {
                                            double rk = cc + 3 + 0.18 * log2(double(q));
                                            nxt.push_back({q, cc + 3, p, rk, {itr->second, {'*', qa, q, a}, {'+', cv, qa, r}}});
                                        }
                                    }
                                }
                            }
                        }
                        sort(nxt.begin(), nxt.end(), [](const CandB &x, const CandB &y) { return x.rank < y.rank; });
                        front.clear();
                        unordered_set<Int> seen_b;
                        for (auto &cb : nxt) {
                            if (seen_b.insert(cb.v).second) {
                                front.push_back(int(hist.size()));
                                hist.push_back({cb.v, cb.cost, cb.par, move(cb.step_ops)});
                                if (front.size() >= 10) break;
                            }
                        }
                    }
                    if (beam_ok) {
                        best_sol = move(beam_sol);
                        best_k = best_sol.size();
                    }
                }
                if (best_k > int(removed.size()) + 1) return false;
                for (const auto &nd : best_sol) {
                    if (!live.count(nd.val)) {
                        live.insert(nd.val);
                        live_v.push_back(nd.val);
                        added.push_back(nd);
                    }
                }
                if (added.size() > removed.size() + 1) return false;
            }

            int delta = int(added.size()) - int(removed.size());
            double u01 = double(rng() % 100000) / 100000.0;
            bool accept = (delta <= 0) || (delta == 1 && temp > 0.01 && u01 < exp(-double(delta) / temp));
            if (!accept) return false;

            auto bak = defs;
            for (Int r : removed) defs.erase(r);
            for (const auto &nd : added) defs[nd.val] = nd;
            if (has_cycle(defs, sset)) { defs = move(bak); return false; }
            defs = prune_dead(sset, targets, defs);
            int new_belady = fast_belady_ops(sset, targets, defs, 48);
            if (new_belady >= 1000000) { defs = move(bak); return false; }
            int bdelta = new_belady - cur_belady;
            if (bdelta > 1 || (bdelta == 1 && !(temp > 0.01 && u01 < exp(-1.0 / temp)))) {
                defs = move(bak); return false;
            }
            cur_belady = new_belady;
            table_dirty = true;
            if (new_belady < best_belady || (new_belady == best_belady && defs.size() < best_defs.size())) {
                best_belady = new_belady;
                best_defs = defs;
            }
            return true;
        };

        int accepts = 0;
        for (int it = 0; it < iters; ++it) {
            double frac = double(it) / max(1, iters - 1);
            double temp = 0.35 * pow(0.05, frac);
            if (defs.empty()) break;
            vector<Int> keys;
            keys.reserve(defs.size());
            for (const auto &kv : defs) keys.push_back(kv.first);
            Int r1 = keys[rng() % keys.size()];
            vector<Int> roots = {r1};
            if ((it % 3 == 0) && keys.size() > 1) {
                Int r2 = keys[rng() % keys.size()];
                if (r2 != r1) roots.push_back(r2);
            }
            if (try_rebuild_cone(roots, temp)) accepts++;
        }

        auto t1 = chrono::steady_clock::now();
        double sec = chrono::duration<double>(t1 - t0).count();
        cout << "INIT=" << init_sz << " BEST=" << best_defs.size()
             << " DELTA=" << (int(best_defs.size()) - int(init_sz))
             << " ACCEPTS=" << accepts << " TIME=" << sec << "s\n";
        cout << best_defs.size();
        for (const auto &kv : best_defs) {
            cout << " " << kv.second.op << " " << kv.second.a << " " << kv.second.b << " " << kv.second.val;
        }
        cout << "\n" << flush;
    }
    return 0;
}
