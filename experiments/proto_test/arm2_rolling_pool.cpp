#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <iostream>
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

static unordered_map<Int, OpNode> prune_dead(
    const unordered_set<Int> &sset,
    const unordered_set<Int> &tset,
    const unordered_map<Int, OpNode> &defs
) {
    unordered_set<Int> keep;
    vector<Int> stk(tset.begin(), tset.end());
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
    for (Int v : keep) out[v] = defs.at(v);
    return out;
}

static bool has_cycle(const unordered_map<Int, OpNode> &defs, const unordered_set<Int> &sset) {
    unordered_map<Int, int> st;
    for (const auto &kv : defs) {
        if (st[kv.first] == 2) continue;
        vector<pair<Int, bool>> stk = {{kv.first, false}};
        while (!stk.empty()) {
            auto [u, exp] = stk.back(); stk.pop_back();
            if (sset.count(u) || !defs.count(u)) continue;
            if (exp) { st[u] = 2; continue; }
            if (st[u] == 2) continue;
            if (st[u] == 1) return true;
            st[u] = 1; stk.push_back({u, true});
            const auto &nd = defs.at(u);
            stk.push_back({nd.a, false}); stk.push_back({nd.b, false});
        }
    }
    return false;
}

// Synthesize V using rolling pool P + 2-op products, with exact binary fallback for small values
static vector<OpNode> synth_val(
    Int V,
    const vector<Int> &pool,
    const unordered_set<Int> &pool_set,
    const vector<pair<Int, pair<Int, Int>>> &prods,
    Int limit,
    int max_cost,
    int beam_w = 18
) {
    if (pool_set.count(V)) return {};
    if (max_cost <= 0) return {};
    for (Int a : pool) {
        if (V > a && pool_set.count(V - a)) return {{'+', V, a, V - a}};
        if (V + a <= limit && pool_set.count(V + a)) return {{'-', V, V + a, a}};
        if (V % a == 0 && pool_set.count(V / a)) return {{'*', V, a, V / a}};
    }
    if (max_cost <= 1) return {};

    struct State { Int rem; int cost; vector<OpNode> ops; };
    vector<State> beam = {{V, 0, {}}};
    vector<OpNode> best_ops;
    int best_cost = max_cost + 1;

    for (int depth = 0; depth < min(8, max_cost); ++depth) {
        vector<State> nxt;
        for (const auto &st : beam) {
            if (st.cost + 1 >= best_cost) continue;
            Int R = st.rem;
            for (Int p : pool) {
                if (R > p && pool_set.count(R - p)) {
                    best_cost = st.cost + 1; best_ops = st.ops;
                    best_ops.push_back({'+', R, p, R - p});
                    break;
                }
                if (R + p <= limit && pool_set.count(R + p)) {
                    best_cost = st.cost + 1; best_ops = st.ops;
                    best_ops.push_back({'-', R, R + p, p});
                    break;
                }
                if (R % p == 0 && pool_set.count(R / p)) {
                    best_cost = st.cost + 1; best_ops = st.ops;
                    best_ops.push_back({'*', R, p, R / p});
                    break;
                }
            }
            if (st.cost + 2 < best_cost) {
                auto it = lower_bound(prods.begin(), prods.end(), make_pair(R, make_pair(0LL, 0LL)));
                int lo = max(0, int(it - prods.begin()) - 4);
                int hi = min(int(prods.size()), int(it - prods.begin()) + 4);
                for (int k = lo; k < hi; ++k) {
                    Int pr = prods[k].first, p1 = prods[k].second.first, p2 = prods[k].second.second;
                    Int diff = (R >= pr) ? (R - pr) : (pr - R);
                    if (diff == 0) {
                        best_cost = st.cost + 1; best_ops = st.ops;
                        best_ops.push_back({'*', R, p1, p2});
                    } else if (pool_set.count(diff)) {
                        best_cost = st.cost + 2; best_ops = st.ops;
                        best_ops.push_back({'*', pr, p1, p2});
                        best_ops.push_back({R > pr ? '+' : '-', R, pr, diff});
                    }
                }
            }
            if (R <= 1000000 || st.cost + 2 >= best_cost) continue;
            for (const auto &pr_item : prods) {
                Int d = pr_item.first;
                if (d < (1LL << 15) || d > R) continue;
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
                    } else if (pool_set.count(rem) && st.cost + 3 < best_cost) {
                        State ns = st; ns.rem = qq; ns.cost += 3;
                        ns.ops.push_back({'*', d, p1, p2});
                        ns.ops.push_back({'*', prod, qq, d});
                        ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                        nxt.push_back(move(ns));
                    }
                }
            }
            for (Int d : pool) {
                if (d < 16 || d > R) continue;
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
                        ns.ops.push_back({R > prod ? '+' : '-', R, prod, rem});
                        nxt.push_back(move(ns));
                    }
                }
            }
        }
        if (nxt.empty()) break;
        sort(nxt.begin(), nxt.end(), [](const State &a, const State &b) {
            return (a.cost + 0.55 * log2(double(max<Int>(2, a.rem)))) < (b.cost + 0.55 * log2(double(max<Int>(2, b.rem))));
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
    Int limit; int ns, nt, nd;
    if (!(cin >> limit >> ns >> nt >> nd)) return 0;
    vector<Int> starts(ns), targets(nt);
    for (int i = 0; i < ns; ++i) cin >> starts[i];
    for (int i = 0; i < nt; ++i) cin >> targets[i];
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> tset(targets.begin(), targets.end());
    unordered_map<Int, OpNode> defs;
    for (int i = 0; i < nd; ++i) {
        string ops; Int a, b, v; cin >> ops >> a >> b >> v;
        defs[v] = {ops[0], v, a, b};
    }
    defs = prune_dead(sset, tset, defs);
    int init_sz = int(defs.size());
    auto t0 = chrono::steady_clock::now();

    // Rolling pool: starts + <= 2^28 values in defs (expanded with 1-op sums/diffs of top small hubs)
    vector<Int> pool = starts;
    unordered_set<Int> pool_set = sset;
    for (const auto &kv : defs) {
        if (kv.first <= (1LL << 28) && pool_set.insert(kv.first).second) pool.push_back(kv.first);
    }
    sort(pool.begin(), pool.end());
    if (pool.size() > 80) pool.resize(80);
    pool_set.clear();
    for (Int v : pool) pool_set.insert(v);

    vector<pair<Int, pair<Int, Int>>> prods;
    auto rebuild_prods = [&]() {
        prods.clear();
        for (size_t i = 0; i < pool.size(); ++i) {
            for (size_t j = i; j < pool.size(); ++j) {
                BigInt pr = BigInt(pool[i]) * BigInt(pool[j]);
                if (pr <= BigInt(limit) && pr <= (1LL << 42)) prods.push_back({Int(pr), {pool[i], pool[j]}});
            }
        }
        sort(prods.begin(), prods.end());
    };
    rebuild_prods();

    // Joint 2-target cluster anchor search:
    // For pairs (T_i, T_j) within T_j / 8 whose combined excl >= 12,
    // test shared anchor A = p_1 * p_2 (from 20-31b pool values) near (T_i + T_j)/2 or T_i!
    vector<int> idx(nt);
    for (int i = 0; i < nt; ++i) idx[i] = i;
    sort(idx.begin(), idx.end(), [&](int a, int b) { return targets[a] < targets[b]; });

    int cluster_wins = 0;
    for (int k = 0; k + 1 < nt; ++k) {
        Int T1 = targets[idx[k]], T2 = targets[idx[k + 1]];
        if (T2 - T1 >= T2 / 8) continue;
        unordered_set<Int> other_set = tset;
        other_set.erase(T1); other_set.erase(T2);
        auto without_pair = prune_dead(sset, other_set, defs);
        int excl_pair = int(defs.size()) - int(without_pair.size());
        if (excl_pair < 10) continue;

        // Candidate anchors: A = p_1 * p_2 where p_1 ~ 20-31b and p_2 = round(T_mid / p_1)
        Int Tmid = (T1 + T2) / 2;
        vector<tuple<Int, Int, Int>> cand_anchors; // (|T1-A| + |T2-A|, A, p1)
        for (Int p1 : pool) {
            if (p1 < (1LL << 16) || p1 > (1LL << 31)) continue;
            Int q = Tmid / p1;
            if (q < (1LL << 16)) continue;
            for (Int qq : {q, q + 1}) {
                BigInt A = BigInt(p1) * BigInt(qq);
                if (A <= 0 || A > BigInt(limit)) continue;
                cand_anchors.push_back({llabs(T1 - Int(A)) + llabs(T2 - Int(A)), Int(A), p1});
            }
        }
        sort(cand_anchors.begin(), cand_anchors.end());
        if (cand_anchors.size() > 8) cand_anchors.resize(8);
        for (auto [dist, A, p1] : cand_anchors) {
            Int q = A / p1;
            auto ops_q = synth_val(q, pool, pool_set, prods, limit, 5, 14);
            if (ops_q.empty() && !pool_set.count(q)) continue;
            int cost_A = int(ops_q.size()) + 1;
            Int d1 = llabs(T1 - A), d2 = llabs(T2 - A);
            int budget = excl_pair - cost_A - 2;
            if (budget <= 2) continue;
            auto ops_d1 = synth_val(d1, pool, pool_set, prods, limit, budget - 1, 14);
            if (ops_d1.empty() && !pool_set.count(d1)) continue;
            int rem_b = budget - int(ops_d1.size()) - 1;
            auto ops_d2 = synth_val(d2, pool, pool_set, prods, limit, rem_b, 14);
            if (ops_d2.empty() && !pool_set.count(d2)) continue;
            auto trial = without_pair;
            for (const auto &op : ops_q) trial[op.val] = op;
            trial[A] = {'*', A, p1, q};
            for (const auto &op : ops_d1) trial[op.val] = op;
            trial[T1] = {T1 > A ? '+' : '-', T1, A, d1};
            for (const auto &op : ops_d2) trial[op.val] = op;
            trial[T2] = {T2 > A ? '+' : '-', T2, A, d2};
            if (!has_cycle(trial, sset)) {
                trial = prune_dead(sset, tset, trial);
                if (int(trial.size()) < int(defs.size())) {
                    cout << "  CLUSTER WIN: T1=" << T1 << " T2=" << T2 << " A=" << A
                         << " " << defs.size() << "->" << trial.size() << "\n";
                    defs = move(trial);
                    cluster_wins++;
                    // Rolling pool update: add new <= 2^28 intermediates
                    for (const auto &kv : defs) {
                        if (kv.first <= (1LL << 28) && pool_set.insert(kv.first).second) pool.push_back(kv.first);
                    }
                    sort(pool.begin(), pool.end());
                    if (pool.size() > 80) pool.resize(80);
                    pool_set.clear(); for (Int v : pool) pool_set.insert(v);
                    rebuild_prods();
                    break;
                }
            }
        }
    }

    auto t1 = chrono::steady_clock::now();
    double sec = chrono::duration<double>(t1 - t0).count();
    cout << "INIT=" << init_sz << " FINAL=" << defs.size()
         << " DELTA=" << (int(defs.size()) - init_sz)
         << " CLUSTER_WINS=" << cluster_wins << " TIME=" << sec << "s\n";
    return 0;
}
