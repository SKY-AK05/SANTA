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

static vector<OpNode> synth_overshoot(
    Int V,
    const vector<Int> &pool,
    const unordered_set<Int> &pool_set,
    const vector<pair<Int, pair<Int, Int>>> &prods,
    Int limit,
    int max_cost,
    int beam_w = 14
) {
    if (pool_set.count(V)) return {};
    if (max_cost <= 0) return {};
    for (Int a : pool) {
        if (V > a && pool_set.count(V - a)) return {{'+', V, a, V - a}};
        if (V + a <= limit && pool_set.count(V + a)) return {{'-', V, V + a, a}};
        if (V % a == 0 && pool_set.count(V / a)) return {{'*', V, a, V / a}};
        BigInt prod_v = BigInt(V) * BigInt(a);
        if (a > 1 && prod_v <= BigInt(limit) && pool_set.count(Int(prod_v))) return {{'/', V, Int(prod_v), a}};
    }
    if (max_cost <= 1) return {};

    struct State { Int rem; int cost; vector<OpNode> ops; };
    vector<State> beam = {{V, 0, {}}};
    vector<OpNode> best_ops;
    int best_cost = max_cost + 1;

    for (int depth = 0; depth < min(7, max_cost); ++depth) {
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
            // Overshoot-divide expansion: R = (R * d) / d where d is small pool value (<= 2048)
            if (depth == 0 && st.cost + 2 < best_cost) {
                for (Int d : pool) {
                    if (d <= 1 || d > 2048) continue;
                    BigInt ov = BigInt(R) * BigInt(d);
                    if (ov > BigInt(limit)) break;
                    State ns = st; ns.rem = Int(ov); ns.cost += 1;
                    ns.ops.push_back({'/', R, Int(ov), d});
                    nxt.push_back(move(ns));
                }
            }
            if (st.cost + 2 < best_cost) {
                auto it = lower_bound(prods.begin(), prods.end(), make_pair(R, make_pair(0LL, 0LL)));
                int lo = max(0, int(it - prods.begin()) - 3);
                int hi = min(int(prods.size()), int(it - prods.begin()) + 3);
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

    vector<Int> pool = starts;
    unordered_set<Int> pool_set = sset;
    for (const auto &kv : defs) {
        if (kv.first <= (1LL << 28) && pool_set.insert(kv.first).second) pool.push_back(kv.first);
    }
    sort(pool.begin(), pool.end());
    if (pool.size() > 70) pool.resize(70);
    pool_set.clear(); for (Int v : pool) pool_set.insert(v);

    vector<pair<Int, pair<Int, Int>>> prods;
    for (size_t i = 0; i < pool.size(); ++i) {
        for (size_t j = i; j < pool.size(); ++j) {
            BigInt pr = BigInt(pool[i]) * BigInt(pool[j]);
            if (pr <= BigInt(limit) && pr <= (1LL << 42)) prods.push_back({Int(pr), {pool[i], pool[j]}});
        }
    }
    sort(prods.begin(), prods.end());

    int wins = 0;
    for (int i = 0; i < nt; ++i) {
        Int T = targets[i];
        unordered_set<Int> other_set = tset; other_set.erase(T);
        auto without_t = prune_dead(sset, other_set, defs);
        int excl = int(defs.size()) - int(without_t.size());
        if (excl < 4) continue;
        // Direct overshoot-divide from T
        auto ops = synth_overshoot(T, pool, pool_set, prods, limit, excl - 1, 14);
        if (!ops.empty()) {
            auto trial = without_t;
            for (const auto &op : ops) trial[op.val] = op;
            if (!has_cycle(trial, sset)) {
                trial = prune_dead(sset, tset, trial);
                if (int(trial.size()) < int(defs.size())) {
                    cout << "  OVERSHOOT WIN T=" << T << " " << defs.size() << "->" << trial.size() << "\n";
                    defs = move(trial);
                    wins++;
                }
            }
        }
    }

    auto t1 = chrono::steady_clock::now();
    double sec = chrono::duration<double>(t1 - t0).count();
    cout << "INIT=" << init_sz << " FINAL=" << defs.size()
         << " DELTA=" << (int(defs.size()) - init_sz)
         << " WINS=" << wins << " TIME=" << sec << "s\n";
    return 0;
}
