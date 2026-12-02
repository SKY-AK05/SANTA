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

static vector<OpNode> synth_from_pool(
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
                        best_ops.push_back({R > pr ? '+' : '-', R, pr, diff});
                    }
                }
            }
            if (R <= 1000000 || st.cost + 2 >= best_cost) continue;
            for (const auto &pr_item : prods) {
                Int d = pr_item.first;
                if (d < (1LL << 16) || d > R) continue;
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
    Int limit; int ns, nt, nd;
    if (!(cin >> limit >> ns >> nt >> nd)) return 0;
    vector<Int> starts(ns), targets(nt);
    for (int i = 0; i < ns; ++i) cin >> starts[i];
    for (int i = 0; i < nt; ++i) cin >> targets[i];
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_map<Int, OpNode> defs;
    for (int i = 0; i < nd; ++i) {
        string ops; Int a, b, v; cin >> ops >> a >> b >> v;
        defs[v] = {ops[0], v, a, b};
    }
    defs = prune_dead(sset, targets, defs);
    int init_sz = int(defs.size());
    auto t0 = chrono::steady_clock::now();

    // Build compact pool of small/medium values (<= 2^28) already in defs
    vector<Int> pool = starts;
    unordered_set<Int> pool_set = sset;
    for (const auto &kv : defs) {
        if (kv.first <= (1LL << 28)) {
            if (pool_set.insert(kv.first).second) pool.push_back(kv.first);
        }
    }
    sort(pool.begin(), pool.end());
    if (pool.size() > 70) pool.resize(70);
    pool_set.clear();
    for (Int v : pool) pool_set.insert(v);

    vector<pair<Int, pair<Int, Int>>> prods;
    for (size_t i = 0; i < pool.size(); ++i) {
        for (size_t j = i; j < pool.size(); ++j) {
            BigInt pr = BigInt(pool[i]) * BigInt(pool[j]);
            if (pr <= BigInt(limit) && pr <= (1LL << 42)) prods.push_back({Int(pr), {pool[i], pool[j]}});
        }
    }
    sort(prods.begin(), prods.end());

    // Try anchor chaining on every target
    int improved = 0;
    for (int i = 0; i < nt; ++i) {
        Int T = targets[i];
        // Compute exclusive cone of T
        vector<Int> other_t;
        for (int j = 0; j < nt; ++j) if (j != i) other_t.push_back(targets[j]);
        auto without_t = prune_dead(sset, other_t, defs);
        int excl = int(defs.size()) - int(without_t.size());
        if (excl < 4) continue;

        // Candidate anchors: other targets or large nodes in without_t within T/2
        vector<Int> anchors;
        for (Int ot : other_t) {
            if (llabs(T - ot) < T / 2) anchors.push_back(ot);
        }
        for (const auto &kv : without_t) {
            if (kv.first > T / 2 && llabs(T - kv.first) < T / 4) anchors.push_back(kv.first);
        }
        sort(anchors.begin(), anchors.end(), [&](Int a, Int b) { return llabs(T - a) < llabs(T - b); });
        if (anchors.size() > 6) anchors.resize(6);

        for (Int A : anchors) {
            Int delta = llabs(T - A);
            if (delta == 0) continue;
            auto ops = synth_from_pool(delta, pool, pool_set, prods, limit, excl - 2, 16);
            if (ops.empty() && !pool_set.count(delta)) continue;
            auto trial = without_t;
            for (const auto &nd_op : ops) trial[nd_op.val] = nd_op;
            trial[T] = {T > A ? '+' : '-', T, T > A ? A : A, delta};
            if (!has_cycle(trial, sset)) {
                trial = prune_dead(sset, targets, trial);
                if (int(trial.size()) < int(defs.size())) {
                    cout << "  improved T=" << T << " via A=" << A << " excl=" << excl
                         << " new_ops=" << (int(ops.size()) + 1)
                         << " total=" << defs.size() << "->" << trial.size() << "\n";
                    defs = move(trial);
                    improved++;
                    break;
                }
            }
        }
    }

    auto t1 = chrono::steady_clock::now();
    double sec = chrono::duration<double>(t1 - t0).count();
    cout << "INIT=" << init_sz << " FINAL=" << defs.size()
         << " DELTA=" << (int(defs.size()) - init_sz)
         << " IMPROVED=" << improved << " TIME=" << sec << "s\n";
    return 0;
}
