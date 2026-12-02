#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using Int = long long;
using BigInt = __int128;

struct OpNode { char op; Int val, a, b; };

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

// Fast 48-register cost-weighted Belady compiler check
static int belady_compile_ops(
    const unordered_set<Int> &sset,
    const vector<Int> &target_order,
    const unordered_map<Int, OpNode> &defs,
    int max_regs = 48
) {
    vector<Int> seq;
    seq.reserve(defs.size());
    unordered_map<Int, int> st;
    vector<pair<Int, bool>> stk;
    for (int i = int(target_order.size()) - 1; i >= 0; --i) stk.push_back({target_order[i], false});
    while (!stk.empty()) {
        auto [v, exp] = stk.back(); stk.pop_back();
        if (sset.count(v) || !defs.count(v)) continue;
        int s = st[v];
        if (exp) { if (s != 2) { st[v] = 2; seq.push_back(v); } continue; }
        if (s == 2) continue;
        if (s == 1) return 1000000;
        st[v] = 1; stk.push_back({v, true});
        const auto &nd = defs.at(v);
        stk.push_back({nd.b, false}); stk.push_back({nd.a, false});
    }
    if (seq.empty()) return 0;
    int n = int(seq.size());
    unordered_map<Int, vector<int>> uses;
    for (int i = 0; i < n; ++i) {
        const auto &nd = defs.at(seq[i]);
        uses[nd.a].push_back(i);
        if (nd.b != nd.a) uses[nd.b].push_back(i);
    }
    unordered_map<Int, int> rcost;
    auto calc_rc = [&](auto &self, Int v) -> int {
        if (sset.count(v) || !defs.count(v)) return 0;
        auto it = rcost.find(v);
        if (it != rcost.end()) return it->second;
        const auto &nd = defs.at(v);
        return rcost[v] = min(10000, 1 + self(self, nd.a) + self(self, nd.b));
    };
    for (const auto &kv : defs) calc_rc(calc_rc, kv.first);

    unordered_map<Int, int> regs;
    vector<int> free_regs;
    int nr = 0;
    for (Int sv : sset) regs[sv] = nr++;
    for (int r = max_regs - 1; r >= nr; --r) free_regs.push_back(r);

    auto nu = [&](Int val, int ci) -> int {
        auto it = uses.find(val);
        if (it == uses.end()) return 1000000000;
        const auto &u = it->second;
        auto p = lower_bound(u.begin(), u.end(), ci);
        return (p == u.end()) ? 1000000000 : *p;
    };
    auto evict = [&](int ci, const vector<int> &forb) -> int {
        int bdead = -1; double bsc = -1.0; Int brv = -1;
        for (const auto &kv : regs) {
            if (sset.count(kv.first)) continue;
            bool blk = false;
            for (int f : forb) if (kv.second == f) { blk = true; break; }
            if (blk) continue;
            int nui = nu(kv.first, ci);
            int dead = (nui == 1000000000) ? 1 : 0;
            double sc = double(nui - ci) / double(max(1, rcost[kv.first]));
            if (dead > bdead || (dead == bdead && sc > bsc)) { bdead = dead; bsc = sc; brv = kv.first; }
        }
        if (brv == -1) return -1;
        int r = regs[brv]; regs.erase(brv); return r;
    };
    int ops = 0;
    auto ens = [&](auto &self, Int val, int ci, vector<int> &locked, int d) -> int {
        auto it = regs.find(val);
        if (it != regs.end()) return it->second;
        if (d > 48 || sset.count(val) || !defs.count(val)) return -1;
        const auto &nd = defs.at(val);
        int ra = self(self, nd.a, ci, locked, d + 1); if (ra < 0) return -1;
        locked.push_back(ra);
        int rb = self(self, nd.b, ci, locked, d + 1);
        locked.pop_back();
        if (rb < 0) return -1;
        int dst = -1;
        if (!free_regs.empty()) { dst = free_regs.back(); free_regs.pop_back(); }
        else {
            vector<int> forb = locked; forb.push_back(ra); forb.push_back(rb);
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
            if (ens(ens, v, i, locked, 0) < 0) return 1000000;
        }
        const auto &nd = defs.at(v);
        Int cf[3] = {nd.a, nd.b, v};
        for (int k = 0; k < 3; ++k) {
            Int ov = cf[k];
            if (k == 1 && ov == nd.a) continue;
            if (k == 2 && (ov == nd.a || ov == nd.b)) continue;
            if (!sset.count(ov) && regs.count(ov) && nu(ov, i + 1) == 1000000000) {
                free_regs.push_back(regs[ov]); regs.erase(ov);
            }
        }
    }
    return ops;
}

// Synthesize arbitrary V using pool P (sorted) via greedy/beam division + 1-2 op residuals
static vector<OpNode> synth_from_pool(
    Int V,
    const vector<Int> &pool,
    const unordered_set<Int> &pool_set,
    Int limit,
    int beam_w = 12
) {
    if (pool_set.count(V)) return {};
    // Quick 1-op check in pool
    for (size_t i = 0; i < pool.size(); ++i) {
        Int a = pool[i];
        if (V > a && pool_set.count(V - a)) return {{'+', V, a, V - a}};
        if (V + a <= limit && pool_set.count(V + a)) return {{'-', V, V + a, a}};
        if (V % a == 0 && pool_set.count(V / a)) return {{'*', V, a, V / a}};
    }
    // Beam search backward from V using pool elements
    struct State {
        Int rem;
        int cost;
        vector<OpNode> ops; // in reverse (to build rem -> parent)
    };
    vector<State> beam = {{V, 0, {}}};
    vector<OpNode> best_ops;
    int best_cost = 100;

    // Precompute 2-element products of pool <= 2^40 for fast lookup
    vector<pair<Int, pair<Int, Int>>> prods;
    for (size_t i = 0; i < pool.size(); ++i) {
        for (size_t j = i; j < pool.size(); ++j) {
            BigInt pr = BigInt(pool[i]) * BigInt(pool[j]);
            if (pr <= BigInt(limit) && pr <= (1LL << 42)) {
                prods.push_back({Int(pr), {pool[i], pool[j]}});
            }
        }
    }
    sort(prods.begin(), prods.end());

    for (int depth = 0; depth < 7; ++depth) {
        vector<State> nxt;
        for (const auto &st : beam) {
            if (st.cost + 1 >= best_cost) continue;
            Int R = st.rem;
            // Check 1-op closure against pool
            for (Int p : pool) {
                if (R > p && pool_set.count(R - p)) {
                    int c = st.cost + 1;
                    if (c < best_cost) {
                        best_cost = c; best_ops = st.ops;
                        best_ops.push_back({'+', R, p, R - p});
                    }
                }
                if (R + p <= limit && pool_set.count(R + p)) {
                    int c = st.cost + 1;
                    if (c < best_cost) {
                        best_cost = c; best_ops = st.ops;
                        best_ops.push_back({'-', R, R + p, p});
                    }
                }
                if (R % p == 0 && pool_set.count(R / p)) {
                    int c = st.cost + 1;
                    if (c < best_cost) {
                        best_cost = c; best_ops = st.ops;
                        best_ops.push_back({'*', R, p, R / p});
                    }
                }
            }
            // Check 2-op closure against prods (R = p1*p2 ± p3)
            if (st.cost + 2 < best_cost) {
                auto it = lower_bound(prods.begin(), prods.end(), make_pair(R, make_pair(0LL, 0LL)));
                int lo = max(0, int(it - prods.begin()) - 3);
                int hi = min(int(prods.size()), int(it - prods.begin()) + 3);
                for (int k = lo; k < hi; ++k) {
                    Int pr = prods[k].first;
                    Int p1 = prods[k].second.first, p2 = prods[k].second.second;
                    Int diff = (R >= pr) ? (R - pr) : (pr - R);
                    if (diff == 0) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'*', R, p1, p2});
                    } else if (pool_set.count(diff)) {
                        best_cost = st.cost + 2; best_ops = st.ops;
                        best_ops.push_back({'*', pr, p1, p2});
                        best_ops.push_back({R > pr ? '+' : '-', R, R > pr ? pr : pr, diff});
                    }
                }
            }
            if (R <= 1000000) continue;
            // Expand by dividing R by pool values AND 2-op prods (20-38b)
            for (const auto &pr_item : prods) {
                Int d = pr_item.first;
                if (d < (1LL << 18) || d > R) continue;
                Int p1 = pr_item.second.first, p2 = pr_item.second.second;
                Int q = R / d;
                if (q < 2) continue;
                for (Int qq : {q, q + 1}) {
                    if (qq <= 0 || BigInt(qq) * BigInt(d) > BigInt(limit)) continue;
                    Int prod = qq * d;
                    Int rem = (R >= prod) ? (R - prod) : (prod - R);
                    if (rem == 0) {
                        State ns = st; ns.rem = qq; ns.cost += 2;
                        ns.ops.push_back({'*', d, p1, p2});
                        ns.ops.push_back({'*', R, qq, d});
                        nxt.push_back(move(ns));
                    } else if (pool_set.count(rem)) {
                        State ns = st; ns.rem = qq; ns.cost += 3;
                        ns.ops.push_back({'*', d, p1, p2});
                        ns.ops.push_back({'*', prod, qq, d});
                        ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                        nxt.push_back(move(ns));
                    }
                }
            }
            for (Int d : pool) {
                if (d < 16) continue;
                Int q = R / d;
                if (q < 2) continue;
                for (Int qq : {q, q + 1}) {
                    if (qq <= 0 || BigInt(qq) * BigInt(d) > BigInt(limit)) continue;
                    Int prod = qq * d;
                    Int rem = (R >= prod) ? (R - prod) : (prod - R);
                    if (rem == 0) {
                        State ns = st; ns.rem = qq; ns.cost += 1;
                        ns.ops.push_back({'*', R, qq, d});
                        nxt.push_back(move(ns));
                    } else if (pool_set.count(rem)) {
                        State ns = st; ns.rem = qq; ns.cost += 2;
                        ns.ops.push_back({'*', prod, qq, d});
                        ns.ops.push_back({R > prod ? '+' : '-', R, R > prod ? prod : prod, rem});
                        nxt.push_back(move(ns));
                    } else if (rem < qq && rem < (1LL << 26)) {
                        // Also allow 1-op residual if rem is a sum/diff of 2 pool values
                        bool added_r = false;
                        for (Int p : pool) {
                            if (p >= rem) break;
                            if (pool_set.count(rem - p)) {
                                State ns = st; ns.rem = qq; ns.cost += 3;
                                ns.ops.push_back({'+', rem, p, rem - p});
                                ns.ops.push_back({'*', prod, qq, d});
                                ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                                nxt.push_back(move(ns));
                                added_r = true; break;
                            }
                        }
                        if (!added_r && rem <= 65536) {
                            // Exact binary/NAF fallback for rem <= 65536
                            State ns = st; ns.rem = qq;
                            vector<OpNode> rops;
                            Int cur = 0;
                            for (int b = 16; b >= 0; --b) {
                                if ((rem >> b) & 1) {
                                    Int bitv = (1LL << b);
                                    if (!pool_set.count(bitv)) {
                                        // build from closest power of 2 in pool
                                        Int base = (b >= 12) ? 4096 : (b >= 8) ? 256 : (b >= 4) ? 16 : 1;
                                        int sh = (b >= 12) ? (b - 12) : (b >= 8) ? (b - 8) : (b >= 4) ? (b - 4) : b;
                                        Int acc = base;
                                        for (int s = 0; s < sh; ++s) { rops.push_back({'+', acc * 2, acc, acc}); acc *= 2; }
                                        bitv = acc;
                                    }
                                    if (cur == 0) cur = bitv;
                                    else { rops.push_back({'+', cur + bitv, cur, bitv}); cur += bitv; }
                                }
                            }
                            ns.cost += 2 + int(rops.size());
                            for (auto &ro : rops) ns.ops.push_back(ro);
                            ns.ops.push_back({'*', prod, qq, d});
                            ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                            nxt.push_back(move(ns));
                        }
                    }
                }
            }
        }
        if (nxt.empty()) break;
        sort(nxt.begin(), nxt.end(), [](const State &a, const State &b) {
            double sa = a.cost + 0.55 * log2(double(max<Int>(2, a.rem)));
            double sb = b.cost + 0.55 * log2(double(max<Int>(2, b.rem)));
            return sa < sb;
        });
        beam.clear();
        unordered_set<Int> seen;
        for (auto &s : nxt) {
            if (seen.insert(s.rem).second) {
                beam.push_back(move(s));
                if (int(beam.size()) >= beam_w) break;
            }
        }
    }
    return best_ops;
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    Int limit; int ns, nt;
    if (!(cin >> limit >> ns >> nt)) return 0;
    vector<Int> starts(ns), targets(nt);
    for (int i = 0; i < ns; ++i) cin >> starts[i];
    for (int i = 0; i < nt; ++i) cin >> targets[i];

    auto t0 = chrono::steady_clock::now();
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_map<Int, OpNode> pool_defs;
    unordered_set<Int> pool_set = sset;
    vector<Int> pool = starts;

    auto add_node = [&](char op, Int a, Int b) -> Int {
        Int v = 0;
        if (!safe_op(op, a, b, limit, v)) return -1;
        if (pool_set.insert(v).second) {
            pool_defs[v] = {op, v, a, b};
            pool.push_back(v);
        }
        return v;
    };

    // Build compact ~28-value multi-scale pool: powers of 2 + 10-22b + 26-31b
    Int one = add_node('/', starts[0], starts[0]);
    Int two = add_node('+', one, one);
    Int four = add_node('+', two, two);
    Int p16 = add_node('*', four, four);
    Int p256 = add_node('*', p16, p16);
    Int p65536 = add_node('*', p256, p256);
    Int p32768 = add_node('/', p65536, two);
    Int p128 = add_node('/', p32768, p256);
    Int p4096 = add_node('*', p16, p256);
    (void)p128; (void)p4096;

    // Add compact 10-22b hubs from starts & powers of 2 (keep pool <= 28)
    for (size_t i = 0; i < starts.size() && pool_defs.size() < 28; ++i) {
        for (size_t j = i; j < starts.size() && pool_defs.size() < 28; ++j) {
            add_node('+', starts[i], starts[j]);
            if (pool_defs.size() < 28) add_node('*', starts[i], starts[j]);
            if (starts[i] != starts[j] && pool_defs.size() < 28)
                add_node('-', max(starts[i], starts[j]), min(starts[i], starts[j]));
        }
        if (pool_defs.size() < 28) add_node('*', starts[i], p256);
        if (pool_defs.size() < 28) add_node('+', starts[i], p256);
    }
    sort(pool.begin(), pool.end());

    // Direct synthesis cost of each target from pool
    vector<vector<OpNode>> direct_ops(nt);
    vector<int> direct_cost(nt, 999);
    for (int i = 0; i < nt; ++i) {
        direct_ops[i] = synth_from_pool(targets[i], pool, pool_set, limit, 16);
        if (!direct_ops[i].empty()) direct_cost[i] = int(direct_ops[i].size());
    }

    // Cluster nearby targets: check if T_j = T_i ± delta is cheaper than direct_cost[j]
    vector<int> idx(nt);
    for (int i = 0; i < nt; ++i) idx[i] = i;
    sort(idx.begin(), idx.end(), [&](int a, int b) { return targets[a] < targets[b]; });

    int total_target_ops = 0;
    int chained = 0;
    unordered_map<Int, OpNode> full_defs = pool_defs;
    for (int k = 0; k < nt; ++k) {
        int ti = idx[k];
        int best_c = direct_cost[ti];
        vector<OpNode> best_o = direct_ops[ti];
        // Check chaining from previous targets in cluster
        for (int prev = max(0, k - 4); prev < k; ++prev) {
            int tj = idx[prev];
            Int diff = targets[ti] - targets[tj];
            if (diff > 0 && diff < targets[ti] / 2) {
                auto do_ops = synth_from_pool(diff, pool, pool_set, limit, 12);
                if (!do_ops.empty() && int(do_ops.size()) + 1 < best_c) {
                    best_c = int(do_ops.size()) + 1;
                    best_o = move(do_ops);
                    best_o.push_back({'+', targets[ti], targets[tj], diff});
                    chained++;
                }
            }
        }
        total_target_ops += best_c;
        for (const auto &nd : best_o) full_defs[nd.val] = nd;
    }

    vector<Int> sorted_targets;
    for (int k = 0; k < nt; ++k) sorted_targets.push_back(targets[idx[k]]);
    int belady = belady_compile_ops(sset, sorted_targets, full_defs, 48);
    auto t1 = chrono::steady_clock::now();
    double sec = chrono::duration<double>(t1 - t0).count();
    cout << "pool_size=" << pool_defs.size()
         << " target_ops=" << total_target_ops
         << " dag_nodes=" << full_defs.size()
         << " belady_48reg=" << belady
         << " chained=" << chained
         << " time=" << sec << "s\n";
    return 0;
}
