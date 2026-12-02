#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <numeric>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using Int = int64_t;
using BigInt = __int128_t;

struct Expr {
    Int v;
    int a = -1, b = -1;
    char op = 0;
    int cost = 0;
};

struct OpNode {
    char op;
    Int val, a, b;
};

static inline bool safe_apply_op(char op, Int a, Int b, Int limit, Int &out) {
    if (a <= 0 || b <= 0 || a > limit || b > limit) return false;
    BigInt res = 0;
    if (op == '+') res = BigInt(a) + BigInt(b);
    else if (op == '-') {
        if (a <= b) return false;
        res = BigInt(a) - BigInt(b);
    } else if (op == '*') {
        res = BigInt(a) * BigInt(b);
    } else if (op == '/') {
        if (b == 0 || (a % b) != 0) return false;
        res = BigInt(a) / BigInt(b);
    } else return false;
    if (res < 1 || res > BigInt(limit)) return false;
    out = Int(res);
    return true;
}

static Int gcd_u64(Int x, Int y) {
    if (x < 0) x = -x;
    if (y < 0) y = -y;
    while (y != 0) { Int t = x % y; x = y; y = t; }
    return x;
}

static int luby_number(int i) {
    int k = 1;
    while (true) {
        int mask = (1 << k) - 1;
        if (i == mask) return 1 << (k - 1);
        if (i < mask) return luby_number(i - ((1 << (k - 1)) - 1));
        k++;
    }
}

struct Index {
    vector<Int> keys;
    vector<int> ids, used;
    size_t mask, max_probe;
    explicit Index(int bits = 20)
        : keys(1u << bits, 0), ids(1u << bits, -1), mask((1u << bits) - 1), max_probe(1u << bits) {}

    size_t slot(Int v) const {
        uint64_t h = uint64_t(v) * 0x9e3779b97f4a7c15ULL;
        h ^= h >> 31;
        size_t i = h & mask, steps = 0;
        while (keys[i] && keys[i] != v && steps < max_probe) {
            i = (i + 1) & mask;
            steps++;
        }
        return i;
    }
    int get(Int v) const {
        if (v <= 0) return -1;
        size_t i = slot(v);
        return (keys[i] == v) ? ids[i] : -1;
    }
    bool insert(Int v, int id) {
        if (v <= 0 || used.size() + 1 >= keys.size() / 2) return false;
        size_t i = slot(v);
        if (keys[i]) return false;
        used.push_back(int(i));
        keys[i] = v;
        ids[i] = id;
        return true;
    }
    void clear() {
        for (int i : used) { keys[i] = 0; ids[i] = -1; }
        used.clear();
    }
};

struct Dictionary {
    Int limit;
    Index index{20};
    vector<Expr> e;
    array<vector<pair<Int, int>>, 3> sorted;
    int n0 = 0, n1 = 0;
    explicit Dictionary(Int limit) : limit(limit) {}
    void add(Int v, int a = -1, int b = -1, char op = 0, int cost = 0) {
        if (v > 0 && v <= limit && index.insert(v, int(e.size()))) {
            e.push_back({v, a, b, op, cost});
        }
    }
    void combine(int i, int j, int cost) {
        if (i < 0 || j < 0 || i >= int(e.size()) || j >= int(e.size())) return;
        Int a = e[i].v, b = e[j].v, res = 0;
        if (safe_apply_op('+', a, b, limit, res)) add(res, i, j, '+', cost);
        if (a > b && safe_apply_op('-', a, b, limit, res)) add(res, i, j, '-', cost);
        if (b > a && safe_apply_op('-', b, a, limit, res)) add(res, j, i, '-', cost);
        if (safe_apply_op('*', a, b, limit, res)) add(res, i, j, '*', cost);
        if (a > b && safe_apply_op('/', a, b, limit, res)) add(res, i, j, '/', cost);
        if (b > a && safe_apply_op('/', b, a, limit, res)) add(res, j, i, '/', cost);
    }
    void build(const vector<Int> &leaves, const vector<Int> &extra_zero = {}) {
        index.clear();
        e.clear();
        for (auto &s : sorted) s.clear();
        for (Int v : leaves) add(v, -1, -1, 0, 0);
        n0 = int(e.size());
        for (int i = 0; i < n0; i++)
            for (int j = 0; j <= i; j++)
                combine(i, j, 1);
        n1 = int(e.size());
        for (int i = n0; i < n1; i++)
            for (int j = 0; j < n0; j++)
                combine(i, j, 2);
        for (Int v : extra_zero) add(v, -1, -1, 0, 0);
        for (int i = 0; i < int(e.size()); i++) {
            int c = e[i].cost;
            if (c >= 0 && c < 3) sorted[c].emplace_back(e[i].v, i);
        }
        for (auto &s : sorted) sort(s.begin(), s.end());
    }
};

struct Link { int factor = -1, atom = -1; char op = '+'; };
struct State { Int v; int cost = 0, parent = -1; Link link; double rank = 0; };
struct SolutionPath { int total_cost, end_idx, terminal_id; };

struct Search {
    Dictionary &d;
    int width, top_k, best = 1000000;
    vector<State> history, next;
    unordered_map<Int, int> visited;
    vector<SolutionPath> solutions;

    Search(Dictionary &d, int width, int top_k = 1) : d(d), width(max(1, width)), top_k(max(1, top_k)) {}
    int expr_cost(int id) const { return (id < 0 || id >= int(d.e.size())) ? 0 : 1 + d.e[id].cost; }

    void record_solution(int total_cost, int end_idx, int terminal_id) {
        if (end_idx < 0 || end_idx >= int(history.size()) || terminal_id < 0 || terminal_id >= int(d.e.size())) return;
        if (total_cost < best) best = total_cost;
        solutions.push_back({total_cost, end_idx, terminal_id});
        sort(solutions.begin(), solutions.end(), [](const SolutionPath &a, const SolutionPath &b) {
            return a.total_cost < b.total_cost;
        });
        if (int(solutions.size()) > top_k) solutions.resize(top_k);
    }

    void offer(int p, Int v, int f, int a, char op) {
        if (p < 0 || p >= int(history.size()) || v <= 0 || v > d.limit) return;
        int cost = history[p].cost + expr_cost(f) + expr_cost(a);
        int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
        if (cost >= cutoff) return;

        int t = d.index.get(v);
        if (t >= 0 && t < int(d.e.size())) {
            int tot = cost + d.e[t].cost;
            if (tot < cutoff) {
                int idx = int(history.size());
                history.push_back({v, cost, p, {f, a, op}, 0.0});
                record_solution(tot, idx, t);
            }
            return;
        }
        if (cost + 3 >= cutoff || v >= history[p].v) return;

        double rank = cost + 0.18 * log2(double(v));
        if (int(next.size()) == width && rank >= next.back().rank) return;
        auto prev = visited.find(v);
        if (prev != visited.end() && prev->second <= cost) return;

        for (auto it = next.begin(); it != next.end(); ++it) {
            if (it->v == v) {
                if (it->cost <= cost) return;
                next.erase(it);
                break;
            }
        }
        State s{v, cost, p, {f, a, op}, rank};
        auto it = upper_bound(next.begin(), next.end(), rank, [](double k, const State &x) { return k < x.rank; });
        next.insert(it, s);
        if (int(next.size()) > width) next.pop_back();
    }

    void shifted(int p, Int diff, int atom, char op) {
        if (diff <= 0) return;
        int k = __builtin_ctzll(uint64_t(diff));
        while (k >= 4 && k < 62) {
            Int factor_val = Int(1) << k;
            if (factor_val > d.limit) { k--; continue; }
            int f = d.index.get(factor_val);
            if (f >= 0) { offer(p, diff >> k, f, atom, op); break; }
            k--;
        }
    }

    void expand(int p) {
        if (p < 0 || p >= int(history.size())) return;
        Int v = history[p].v;
        for (auto &arr : d.sorted) {
            if (arr.empty()) continue;
            auto it = lower_bound(arr.begin(), arr.end(), make_pair(v, -1));
            for (int k = -4; k < 4; k++) {
                long long pos = (long long)(it - arr.begin()) + k;
                if (pos < 0 || pos >= (long long)arr.size()) continue;
                auto [a, id] = arr[(size_t)pos];
                if (a != v && id >= 0 && id < int(d.e.size())) {
                    Int diff = (v > a) ? (v - a) : (a - v);
                    offer(p, diff, -1, id, v > a ? '+' : 'r');
                }
            }
        }
        int limit_n1 = min(d.n1, int(d.e.size()));
        for (int idx_loop = 0; idx_loop < int(d.e.size()); idx_loop++) {
            if (idx_loop >= limit_n1 && d.e[idx_loop].cost != 0) continue;
            int i = idx_loop;
            Int a = d.e[i].v;
            if (a <= 1) continue;
            Int diff = (v > a) ? (v - a) : (a - v);
            if (diff > 0) {
                if (d.index.get(diff) >= 0) offer(p, diff, -1, i, v > a ? '+' : 'r');
                if (v > a && (diff & 15) == 0) shifted(p, diff, i, '+');
                if (a > v && (diff & 15) == 0) shifted(p, diff, i, 'r');
            }
            if (BigInt(a) + BigInt(v) <= BigInt(d.limit)) {
                Int sum = a + v;
                if (d.index.get(sum) >= 0) offer(p, sum, -1, i, '-');
                if ((sum & 15) == 0) shifted(p, sum, i, '-');
            }
            if (a >= v) continue;
            Int q = v / a, r = v % a;
            if (!r) { offer(p, q, i, -1, '+'); continue; }
            int rid = d.index.get(r);
            if (rid >= 0) offer(p, q, i, rid, '+');
            if (BigInt(a - r) <= BigInt(d.limit) - BigInt(v) && q <= d.limit - 1) {
                rid = d.index.get(a - r);
                if (rid >= 0) offer(p, q + 1, i, rid, '-');
            }
            if (i < d.n0 && q > 64) {
                for (auto &arr : d.sorted) {
                    if (arr.empty()) continue;
                    auto it = lower_bound(arr.begin(), arr.end(), make_pair(q, -1));
                    for (int k = -1; k <= 0; k++) {
                        long long pos = (long long)(it - arr.begin()) + k;
                        if (pos < 0 || pos >= (long long)arr.size()) continue;
                        auto [b, bi] = arr[(size_t)pos];
                        (void)bi;
                        Int mul = 0;
                        if (!safe_apply_op('*', a, b, d.limit, mul) || mul == v) continue;
                        int id = d.index.get(mul);
                        if (id >= 0) {
                            Int mdiff = (mul < v) ? (v - mul) : (mul - v);
                            offer(p, mdiff, -1, id, mul < v ? '+' : 'r');
                        }
                    }
                }
            }
        }
    }

    void run(Int target) {
        if (target <= 0 || target > d.limit) return;
        history.push_back({target, 0, -1, {}, 0.0});
        int id = d.index.get(target);
        if (id >= 0 && id < int(d.e.size())) {
            record_solution(d.e[id].cost, 0, id);
            return;
        }
        vector<int> front{0};
        for (int depth = 0; depth < 24 && !front.empty(); depth++) {
            next.clear();
            int cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (int p : front) {
                if (p >= 0 && p < int(history.size()) && history[p].cost + 3 < cutoff) expand(p);
            }
            front.clear();
            cutoff = (int(solutions.size()) < top_k) ? best + 6 : solutions.back().total_cost;
            for (const State &s : next) {
                if (s.cost + 3 >= cutoff) continue;
                visited[s.v] = s.cost;
                front.push_back(int(history.size()));
                history.push_back(s);
            }
        }
    }
};

struct PuzzleSolver {
    Int limit;
    int num_regs, width;
    vector<Int> starts, targets, extra_seeds, palette, order;
    map<Int, Expr> defs;
    map<Int, pair<Int, Int>> args;

    PuzzleSolver(Int limit, int num_regs, int width)
        : limit(max<Int>(1, limit)), num_regs(max(1, num_regs)), width(max(1, width)) {}

    Int make(char op, Int a, Int b) {
        Int v = 0;
        if (!safe_apply_op(op, a, b, limit, v)) throw runtime_error("oob");
        if (!defs.count(v)) {
            defs[v] = {v, -1, -1, op, 0};
            args[v] = {a, b};
            order.push_back(v);
        }
        return v;
    }

    Int binary(Int v) {
        if (v <= 0) throw runtime_error("nonpos");
        if (defs.count(v)) return v;
        if (v == 1) return make('/', starts.at(0), starts.at(0));
        Int h = binary(v / 2);
        Int twice = make('+', h, h);
        return (v % 2) ? make('+', twice, 1) : twice;
    }

    Int power(int k) {
        if (k < 0 || k >= 62) throw runtime_error("exp");
        Int v = Int(1) << k;
        if (v > limit) throw runtime_error("pow_oob");
        if (defs.count(v)) return v;
        if (k == 0) return binary(1);
        if (k == 1) return make('+', 1, 1);
        Int right = power(k - k / 2), left = power(k / 2);
        return make('*', left, right);
    }

    void setup() {
        for (Int v : starts) {
            if (v <= 0 || v > limit) throw runtime_error("start");
            defs[v] = {v, -1, -1, 0, 0};
        }
        if (!defs.count(1)) make('/', starts[0], starts[0]);
        palette = {1};
        for (int k : {1, 2, 3, 4, 5, 6, 7, 8, 10, 12, 16, 20, 24, 32, 40, 48}) {
            if (k < 62 && (Int(1) << k) <= limit) { try { palette.push_back(power(k)); } catch (...) {} }
        }
        for (int i : {3, 5, 7, 9, 11, 13, 15, 17, 19, 23, 31}) {
            if (i <= limit) {
                try {
                    if (!defs.count(i)) {
                        if ((i == 11 || i == 13 || i == 19 || i == 23) && defs.count(i - (i == 23 ? 16 : 8)) && defs.count(i == 23 ? 16 : 8))
                            make('+', i - (i == 23 ? 16 : 8), i == 23 ? 16 : 8);
                        else if ((i & (i + 1)) == 0 && i + 1 <= limit && defs.count(i + 1) && defs.count(1))
                            make('-', i + 1, 1);
                        else binary(i);
                    }
                    palette.push_back(i);
                } catch (...) {}
            }
        }
        map<Int, int> gcd_freq;
        for (size_t i = 0; i < targets.size(); i++)
            for (size_t j = i + 1; j < targets.size(); j++) {
                Int g = gcd_u64(targets[i], targets[j]);
                if (g > 1024 && g <= limit && !defs.count(g)) gcd_freq[g]++;
            }
        vector<pair<int, Int>> ranked_gcds;
        for (const auto &kv : gcd_freq) if (kv.second >= 2) ranked_gcds.emplace_back(kv.second, kv.first);
        sort(ranked_gcds.rbegin(), ranked_gcds.rend());
        for (size_t idx = 0; idx < ranked_gcds.size() && idx < 3; idx++) {
            Int g_val = ranked_gcds[idx].second;
            try { if (!defs.count(g_val)) binary(g_val); palette.push_back(g_val); } catch (...) {}
        }
        for (Int s : extra_seeds) {
            if (s > 1 && s <= limit) {
                try { if (!defs.count(s)) binary(s); palette.push_back(s); } catch (...) {}
            }
        }
    }

    Int materialize(Dictionary &d, int id) {
        if (id < 0 || id >= int(d.e.size())) throw runtime_error("bad_id");
        const Expr &e = d.e[id];
        if (defs.count(e.v)) return e.v;
        if (e.a < 0 || e.b < 0) throw runtime_error("unbuilt_leaf");
        Int right = materialize(d, e.b);
        Int left = materialize(d, e.a);
        return make(e.op, left, right);
    }

    void build_leaves(Dictionary &d, const set<Int> &done) {
        vector<Int> leaves;
        set<Int> used;
        auto add = [&](Int v) { if (v > 0 && v <= limit && used.insert(v).second) leaves.push_back(v); };
        for (Int v : palette) add(v);
        for (Int v : starts) add(v);
        for (Int v : extra_seeds) if (leaves.size() < 52) add(v);
        for (auto it = done.rbegin(); it != done.rend() && leaves.size() < 58; ++it) add(*it);
        for (auto it = order.rbegin(); it != order.rend() && leaves.size() < 62; ++it) add(*it);
        d.build(leaves, order);
    }

    void solve_full() {
        setup();
        Dictionary d(limit);
        set<Int> done;
        int last_built_done = -1;
        const int dict_rebuild_stride = 1;
        auto try_search_target = [&](Int target) -> bool {
            Search s(d, width, 1);
            s.run(target);
            if (s.solutions.empty()) return false;
            const auto &sol = s.solutions[0];
            auto defs_bak = defs; auto args_bak = args; auto order_bak = order;
            bool ok = false;
            try {
                Int v = materialize(d, sol.terminal_id);
                int steps = 0;
                for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                    if (++steps > 64) throw runtime_error("cyc");
                    Link l = s.history[p].link;
                    if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                    if (l.atom >= 0) {
                        Int a = materialize(d, l.atom);
                        v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                    }
                }
                if (v == target) ok = true;
            } catch (...) {}
            if (!ok) { defs = move(defs_bak); args = move(args_bak); order = move(order_bak); }
            return ok;
        };
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (!defs.count(target)) {
                if (last_built_done < 0 || int(done.size()) - last_built_done >= dict_rebuild_stride) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                }
                bool ok = try_search_target(target);
                if (!ok && int(done.size()) != last_built_done) {
                    build_leaves(d, done);
                    last_built_done = int(done.size());
                    ok = try_search_target(target);
                }
                if (!ok) binary(target);
            }
            done.insert(target);
        }
    }

    vector<vector<OpNode>> beam_topk_chains(int top_k) {
        vector<vector<OpNode>> all_chains;
        for (int pass = 0; pass < 2; ++pass) {
            setup();
            Dictionary d(limit);
            set<Int> done;
            build_leaves(d, done);
            vector<Int> tlist = targets;
            if (pass == 1) {
                sort(tlist.begin(), tlist.end(), [&](Int a, Int b) {
                    Int ga = 0, gb = 0;
                    for (Int u : targets) {
                        if (u != a) ga = max(ga, gcd_u64(a, u));
                        if (u != b) gb = max(gb, gcd_u64(b, u));
                    }
                    return ga > gb;
                });
            } else {
                sort(tlist.begin(), tlist.end());
            }
            for (Int target : tlist) {
                if (target <= 0 || target > limit || done.count(target)) continue;
                if (find(starts.begin(), starts.end(), target) != starts.end()) continue;
                Search s(d, width, top_k);
                s.run(target);
                bool committed_best = false;
                for (const auto &sol : s.solutions) {
                    auto defs_bak = defs; auto args_bak = args; auto order_bak = order;
                    size_t start_ord = order.size();
                    try {
                        Int v = materialize(d, sol.terminal_id);
                        int steps = 0;
                        for (int p = sol.end_idx; p >= 0 && p < int(s.history.size()) && s.history[p].parent >= 0; p = s.history[p].parent) {
                            if (++steps > 64) throw runtime_error("cyc");
                            Link l = s.history[p].link;
                            if (l.factor >= 0) v = make('*', v, materialize(d, l.factor));
                            if (l.atom >= 0) {
                                Int a = materialize(d, l.atom);
                                v = (l.op == 'r') ? make('-', a, v) : make(l.op, v, a);
                            }
                        }
                        if (v == target && start_ord < order.size()) {
                            vector<OpNode> chain;
                            for (size_t idx = start_ord; idx < order.size(); ++idx) {
                                Int val = order[idx];
                                auto [a, b] = args[val];
                                chain.push_back({defs[val].op, val, a, b});
                            }
                            all_chains.push_back(move(chain));
                            if (!committed_best) {
                                committed_best = true;
                                for (size_t idx = start_ord; idx < order.size(); ++idx) {
                                    Int val = order[idx];
                                    if (!done.count(val) && done.size() < 240) {
                                        done.insert(val);
                                        d.add(val);
                                    }
                                }
                                continue;
                            }
                        }
                    } catch (...) {}
                    defs = move(defs_bak); args = move(args_bak); order = move(order_bak);
                }
            }
        }
        return all_chains;
    }

    void luby_local_refine(int max_iters) {
        if (order.size() < 2 || max_iters <= 0) return;
        set<Int> start_set(starts.begin(), starts.end()), target_set(targets.begin(), targets.end());
        set<Int> live; unordered_map<Int, int> use_cnt; vector<Int> live_order;
        auto mark_live = [&](auto &&self, Int v) -> void {
            if (start_set.count(v) || live.count(v) || !args.count(v)) return;
            live.insert(v);
            auto [a, b] = args.at(v);
            use_cnt[a]++; if (a != b) use_cnt[b]++;
            self(self, a); self(self, b);
            live_order.push_back(v);
        };
        for (Int t : targets) mark_live(mark_live, t);
        if (live_order.size() < 2) return;
        unordered_map<Int, int> pos;
        for (Int s : starts) pos[s] = 0;
        for (size_t i = 0; i < live_order.size(); ++i) pos[live_order[i]] = int(i) + 1;
        vector<Int> avail_vals(starts.begin(), starts.end());
        for (Int v : live_order) avail_vals.push_back(v);

        uint64_t rng_state = 0x9e3779b97f4a7c15ULL ^ uint64_t(limit) ^ uint64_t(live_order.size());
        auto next_u64 = [&]() -> uint64_t {
            rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7; rng_state ^= rng_state << 17; return rng_state;
        };
        int budget = max_iters, restart = 1;
        while (budget > 0) {
            int burst = min(budget, max(1, luby_number(restart) * 4));
            restart++; budget -= burst;
            size_t cursor = size_t(next_u64() % live_order.size());
            for (int step = 0; step < burst; ++step) {
                Int v = live_order[(cursor + size_t(step)) % live_order.size()];
                if (!args.count(v) || !defs.count(v)) continue;
                auto [cur_a, cur_b] = args[v];
                bool a_single = (!start_set.count(cur_a) && !target_set.count(cur_a) && use_cnt[cur_a] == 1);
                bool b_single = (cur_b != cur_a && !start_set.count(cur_b) && !target_set.count(cur_b) && use_cnt[cur_b] == 1);
                if (!a_single && !b_single) continue;
                int pv = pos[v];
                for (Int x : avail_vals) {
                    auto px_it = pos.find(x);
                    if (px_it == pos.end() || px_it->second >= pv) continue;
                    if ((a_single && x == cur_a) || (b_single && x == cur_b)) continue;
                    if (!start_set.count(x) && !target_set.count(x) && use_cnt[x] == 0) continue;
                    auto try_pair = [&](char new_op, Int lhs, Int rhs) -> bool {
                        auto pl = pos.find(lhs), pr = pos.find(rhs);
                        if (pl == pos.end() || pr == pos.end() || pl->second >= pv || pr->second >= pv) return false;
                        if ((a_single && (lhs == cur_a || rhs == cur_a)) || (b_single && (lhs == cur_b || rhs == cur_b))) return false;
                        if (!start_set.count(lhs) && !target_set.count(lhs) && use_cnt[lhs] == 0) return false;
                        if (!start_set.count(rhs) && !target_set.count(rhs) && use_cnt[rhs] == 0) return false;
                        Int out = 0;
                        if (!safe_apply_op(new_op, lhs, rhs, limit, out) || out != v) return false;
                        use_cnt[cur_a]--; if (cur_b != cur_a) use_cnt[cur_b]--;
                        defs[v].op = new_op; args[v] = {lhs, rhs};
                        use_cnt[lhs]++; if (rhs != lhs) use_cnt[rhs]++;
                        return true;
                    };
                    if (v > x && try_pair('+', x, v - x)) break;
                    if (x > v && try_pair('-', x, x - v)) break;
                    if (x > 1 && (v % x) == 0 && try_pair('*', x, v / x)) break;
                    if (v > 0 && x > v && (x % v) == 0 && try_pair('/', x, x / v)) break;
                }
            }
        }
    }

    vector<array<int, 4>> compile() {
        unordered_map<Int, int> su_w;
        auto calc_w = [&](auto &&self, Int v) -> int {
            auto it = su_w.find(v);
            if (it != su_w.end()) return it->second;
            if (!args.count(v)) return su_w[v] = 1;
            auto [a, b] = args.at(v);
            int wa = self(self, a), wb = self(self, b);
            int w = (wa == wb) ? (wa + 1) : max(wa, wb);
            return su_w[v] = w;
        };
        for (Int t : targets) calc_w(calc_w, t);

        auto compile_with_mode = [&](bool use_sethi) -> vector<array<int, 4>> {
            set<Int> placed(starts.begin(), starts.end()), visiting;
            vector<Int> sequence;
            auto visit = [&](auto &&self, Int v) -> void {
                if (placed.count(v) || visiting.count(v) || !args.count(v)) return;
                visiting.insert(v);
                auto [a, b] = args.at(v);
                if (use_sethi && su_w[b] > su_w[a]) {
                    self(self, b); self(self, a);
                } else {
                    self(self, a); self(self, b);
                }
                visiting.erase(v); placed.insert(v); sequence.push_back(v);
            };
            vector<Int> t_ord = targets;
            if (use_sethi) {
                sort(t_ord.begin(), t_ord.end(), [&](Int x, Int y) { return su_w[x] > su_w[y]; });
            }
            for (Int t : t_ord) visit(visit, t);

            map<Int, vector<int>> uses;
            for (int i = int(sequence.size()) - 1; i >= 0; --i) {
                auto [a, b] = args.at(sequence[i]);
                uses[a].push_back(i);
                if (a != b) uses[b].push_back(i);
            }

            vector<Int> bank(num_regs, 0);
            set<Int> seeds(starts.begin(), starts.end());
            for (size_t i = 0; i < starts.size() && int(i) < num_regs; ++i) {
                if (find(bank.begin(), bank.end(), starts[i]) == bank.end()) bank[i] = starts[i];
            }
            vector<array<int, 4>> program;
            auto emit = [&](auto &&self, Int v, uint64_t locked, int depth) -> int {
                if (depth > 48) throw runtime_error("regalloc depth");
                auto found = find(bank.begin(), bank.end(), v);
                if (found != bank.end()) return int(found - bank.begin());
                if (!args.count(v) || !defs.count(v)) throw runtime_error("missing def");
                auto [a, b] = args.at(v);
                int ra = self(self, a, locked, depth + 1);
                uint64_t next_lock = locked | ((ra >= 0 && ra < 64) ? (1ULL << ra) : 0ULL);
                int rb = self(self, b, next_lock, depth + 1);
                uint64_t both_lock = next_lock | ((rb >= 0 && rb < 64) ? (1ULL << rb) : 0ULL);
                int rd = -1, latest = -1;
                for (int k = 0; k < num_regs; k++) {
                    Int old = bank[k];
                    if (k < 64 && ((both_lock >> k) & 1ULL)) continue;
                    if (seeds.count(old) && !uses[old].empty()) continue;
                    if (!old) { rd = k; break; }
                    int nextuse = uses[old].empty() ? 1000000 : uses[old].back();
                    if (nextuse > latest) { rd = k; latest = nextuse; }
                }
                if (rd < 0) {
                    for (int k = 0; k < num_regs; k++) {
                        if (k < 64 && ((both_lock >> k) & 1ULL)) continue;
                        Int old = bank[k];
                        if (!seeds.count(old) || count(bank.begin(), bank.end(), old) > 1) { rd = k; break; }
                    }
                }
                if (rd < 0) throw runtime_error("regalloc fail");
                bank[rd] = v;
                program.push_back({int(defs.at(v).op), ra, rb, rd});
                return rd;
            };
            for (Int v : sequence) {
                auto [a, b] = args.at(v);
                uses[a].pop_back();
                if (a != b) uses[b].pop_back();
                emit(emit, v, 0, 0);
            }
            return program;
        };

        vector<array<int, 4>> best;
        bool has_best = false;
        for (bool use_sethi : {true, false}) {
            try {
                auto p = compile_with_mode(use_sethi);
                if (!has_best || p.size() < best.size()) {
                    best = move(p);
                    has_best = true;
                }
            } catch (...) {}
        }
        if (!has_best) throw runtime_error("regalloc fail");
        return best;
    }
};

// ==============================================================================
// Upgraded Value-Graph LS: <=3-Op MITM + Cluster Destroy + E-Graph + Plateau Walk
// ==============================================================================
static unordered_map<Int, OpNode> prune_dead_nodes(
    const unordered_set<Int> &sset,
    const unordered_set<Int> &unmet,
    const unordered_map<Int, OpNode> &defs
) {
    unordered_map<Int, OpNode> live;
    vector<Int> stk(unmet.begin(), unmet.end());
    while (!stk.empty()) {
        Int v = stk.back(); stk.pop_back();
        if (sset.count(v) || live.count(v)) continue;
        auto it = defs.find(v);
        if (it == defs.end()) continue;
        live[v] = it->second;
        stk.push_back(it->second.a);
        stk.push_back(it->second.b);
    }
    return live;
}

static bool has_cycle_defs(const unordered_set<Int> &sset, const unordered_map<Int, OpNode> &defs) {
    unordered_map<Int, int> st;
    auto dfs = [&](auto &&self, Int v) -> bool {
        if (sset.count(v)) return false;
        auto it = defs.find(v);
        if (it == defs.end()) return true;
        int cur = st[v];
        if (cur == 1) return true;
        if (cur == 2) return false;
        st[v] = 1;
        if (self(self, it->second.a) || self(self, it->second.b)) return true;
        st[v] = 2;
        return false;
    };
    for (const auto &kv : defs) {
        if (st[kv.first] == 0 && dfs(dfs, kv.first)) return true;
    }
    return false;
}

static vector<OpNode> value_graph_ls_cpp(
    const vector<Int> &starts,
    const vector<Int> &targets,
    vector<OpNode> defs_vec,
    Int limit,
    int sweeps,
    int seed
) {
    unordered_set<Int> sset(starts.begin(), starts.end());
    unordered_set<Int> unmet;
    for (Int t : targets) if (!sset.count(t)) unmet.insert(t);
    unordered_map<Int, OpNode> defs;
    for (const auto &nd : defs_vec) defs[nd.val] = nd;
    defs = prune_dead_nodes(sset, unmet, defs);
    unordered_map<Int, OpNode> best_defs = defs;

    mt19937 rng((uint32_t)seed);
    Index one_idx(18);
    vector<OpNode> one_ops;
    one_ops.reserve(16384);

    int cur_sweep = 0;
    auto try_destroy_and_rebuild = [&](const vector<Int> &roots) -> bool {
        unordered_set<Int> removed(roots.begin(), roots.end());
        unordered_map<Int, vector<Int>> users;
        for (const auto &kv : defs) {
            users[kv.second.a].push_back(kv.first);
            if (kv.second.b != kv.second.a) users[kv.second.b].push_back(kv.first);
        }
        vector<Int> q(roots.begin(), roots.end());
        for (size_t qi = 0; qi < q.size(); ++qi) {
            auto uit = users.find(q[qi]);
            if (uit == users.end()) continue;
            for (Int u : uit->second) {
                if (removed.insert(u).second) q.push_back(u);
            }
            if (removed.size() > 20) return false;
        }
        vector<Int> missing;
        for (Int t : unmet) if (removed.count(t)) missing.push_back(t);
        if (missing.empty() || missing.size() > 4) return false;
        sort(missing.begin(), missing.end());

        unordered_set<Int> cur_pool = sset;
        for (const auto &kv : defs) if (!removed.count(kv.first)) cur_pool.insert(kv.first);
        vector<Int> sp(cur_pool.begin(), cur_pool.end());
        sort(sp.begin(), sp.end());

        vector<Int> cand_pool;
        unordered_set<Int> cand_seen;
        auto push_c = [&](Int v) {
            if (cand_seen.insert(v).second) cand_pool.push_back(v);
        };
        for (Int s : starts) if (cur_pool.count(s)) push_c(s);
        for (Int v : sp) if ((v & (v - 1)) == 0 && cand_pool.size() < 48) push_c(v);
        for (Int v : sp) if (v <= 4096 && cand_pool.size() < 72) push_c(v);
        for (Int t : unmet) if (cur_pool.count(t) && cand_pool.size() < 88) push_c(t);
        for (Int v : sp) if (cand_pool.size() < 160) push_c(v);

        one_idx.clear();
        one_ops.clear();
        auto add_1op = [&](char op, Int a, Int b, Int out) {
            if (!cur_pool.count(out) && one_idx.insert(out, int(one_ops.size()))) {
                one_ops.push_back({op, out, a, b});
            }
        };
        for (size_t i = 0; i < cand_pool.size(); ++i) {
            for (size_t j = 0; j <= i; ++j) {
                Int a = cand_pool[i], b = cand_pool[j], out = 0;
                if (safe_apply_op('+', a, b, limit, out)) add_1op('+', a, b, out);
                if (safe_apply_op('*', a, b, limit, out)) add_1op('*', a, b, out);
                if (a > b && safe_apply_op('-', a, b, limit, out)) add_1op('-', a, b, out);
                if (b > a && safe_apply_op('-', b, a, limit, out)) add_1op('-', b, a, out);
                if (a > b && safe_apply_op('/', a, b, limit, out)) add_1op('/', a, b, out);
                if (b > a && safe_apply_op('/', b, a, limit, out)) add_1op('/', b, a, out);
            }
        }

        vector<OpNode> added;
        auto emit_node = [&](const OpNode &nd) {
            if (!cur_pool.count(nd.val)) {
                added.push_back(nd);
                cur_pool.insert(nd.val);
                sp.push_back(nd.val);
            }
        };

        for (Int mt : missing) {
            if (cur_pool.count(mt)) continue;
            vector<OpNode> sol;
            bool found = false;

            for (Int a : sp) {
                if (a < mt && mt % a == 0 && cur_pool.count(mt / a)) { sol = {{'*', mt, a, mt / a}}; found = true; break; }
                if (a > mt && a % mt == 0 && cur_pool.count(a / mt)) { sol = {{'/', mt, a, a / mt}}; found = true; break; }
                if (mt > a && cur_pool.count(mt - a)) { sol = {{'+', mt, a, mt - a}}; found = true; break; }
                if (a > mt && cur_pool.count(a - mt)) { sol = {{'-', mt, a, a - mt}}; found = true; break; }
            }
            if (!found) {
                int h1 = one_idx.get(mt);
                if (h1 >= 0) { sol = {one_ops[h1]}; found = true; }
            }

            if (!found && added.size() + 2 <= removed.size()) {
                for (Int y : sp) {
                    if (y < mt) {
                        int id = one_idx.get(mt - y);
                        if (id >= 0) { sol = {one_ops[id], {'+', mt, one_ops[id].val, y}}; found = true; break; }
                        if (y > 1 && mt % y == 0) {
                            int idm = one_idx.get(mt / y);
                            if (idm >= 0) { sol = {one_ops[idm], {'*', mt, one_ops[idm].val, y}}; found = true; break; }
                        }
                    } else if (y > mt) {
                        int id = one_idx.get(y - mt);
                        if (id >= 0) { sol = {one_ops[id], {'-', mt, y, one_ops[id].val}}; found = true; break; }
                        if (y % mt == 0) {
                            int idd = one_idx.get(y / mt);
                            if (idd >= 0) { sol = {one_ops[idd], {'/', mt, y, one_ops[idd].val}}; found = true; break; }
                        }
                    }
                    if (BigInt(y) + BigInt(mt) <= BigInt(limit)) {
                        int ids = one_idx.get(y + mt);
                        if (ids >= 0) { sol = {one_ops[ids], {'-', mt, one_ops[ids].val, y}}; found = true; break; }
                    }
                    Int diff = (mt > y) ? (mt - y) : (y - mt);
                    if (diff > 0 && (diff & 15) == 0) {
                        int k = __builtin_ctzll(uint64_t(diff));
                        if (k >= 4 && k < 62) {
                            Int f2 = Int(1) << k, q = diff >> k;
                            if (f2 <= limit && cur_pool.count(f2) && cur_pool.count(q)) {
                                sol = {{'*', diff, q, f2}, {mt > y ? '+' : '-', mt, mt > y ? y : y, diff}};
                                if (mt < y) sol[1] = {'-', mt, y, diff};
                                found = true; break;
                            }
                        }
                    }
                }
            }

            if (!found && added.size() + 3 <= removed.size()) {
                size_t scan_lim = min<size_t>(one_ops.size(), 800);
                for (size_t i = 0; i < scan_lim; ++i) {
                    const OpNode &nx = one_ops[i];
                    Int x = nx.val;
                    if (x < mt) {
                        int id = one_idx.get(mt - x);
                        if (id >= 0 && one_ops[id].val != x) {
                            sol = {nx, one_ops[id], {'+', mt, x, one_ops[id].val}}; found = true; break;
                        }
                        if (x > 1 && mt % x == 0) {
                            int idm = one_idx.get(mt / x);
                            if (idm >= 0 && one_ops[idm].val != x) {
                                sol = {nx, one_ops[idm], {'*', mt, x, one_ops[idm].val}}; found = true; break;
                            }
                        }
                    } else if (x > mt) {
                        int id = one_idx.get(x - mt);
                        if (id >= 0 && one_ops[id].val != x) {
                            sol = {nx, one_ops[id], {'-', mt, x, one_ops[id].val}}; found = true; break;
                        }
                    }
                }
                if (!found) {
                    for (Int a : cand_pool) {
                        if (a <= 1 || a >= mt) continue;
                        Int q = mt / a, r = mt % a;
                        if (r > 0 && cur_pool.count(q)) {
                            int ir = one_idx.get(r);
                            Int qa = q * a;
                            if (ir >= 0 && qa <= limit && !cur_pool.count(qa)) {
                                sol = {{'*', qa, q, a}, one_ops[ir], {'+', mt, qa, r}};
                                found = true; break;
                            }
                        }
                        if (r > 0 && cur_pool.count(q + 1)) {
                            Int ar = a - r;
                            int ir = one_idx.get(ar);
                            BigInt qa1 = BigInt(q + 1) * BigInt(a);
                            if (ir >= 0 && qa1 <= BigInt(limit) && !cur_pool.count(Int(qa1))) {
                                sol = {{'*', Int(qa1), q + 1, a}, one_ops[ir], {'-', mt, Int(qa1), one_ops[ir].val}};
                                found = true; break;
                            }
                        }
                    }
                }
            }

            if (!found) return false;
            for (const auto &nd : sol) emit_node(nd);
            if (added.size() > removed.size() + 1) return false;
        }

        int delta = int(added.size()) - int(removed.size());
        double p_up = 0.025 * pow(0.02, double(cur_sweep) / max(1, sweeps - 1));
        bool accept = (delta <= 0) || (delta == 1 && (double(rng() % 10000) / 10000.0) < p_up);
        if (accept) {
            for (Int r : removed) defs.erase(r);
            for (const auto &nd : added) defs[nd.val] = nd;
            defs = prune_dead_nodes(sset, unmet, defs);
            if (defs.size() < best_defs.size()) best_defs = defs;
            return true;
        }
        return false;
    };

    double arm_pulls[4] = {0, 0, 0, 0}, arm_gain[4] = {0, 0, 0, 0};
    for (int sw = 0; sw < sweeps; ++sw) {
        cur_sweep = sw;
        bool run_arm[4] = {false, false, false, false};
        if (sw < 2) {
            run_arm[0] = run_arm[1] = run_arm[2] = run_arm[3] = true;
        } else {
            double ucb[4];
            for (int a = 0; a < 4; ++a) {
                ucb[a] = (arm_pulls[a] < 1.0) ? 1e9 : (arm_gain[a] / arm_pulls[a] + sqrt(2.0 * log(double(sw + 1)) / arm_pulls[a]));
            }
            int b1 = 0, b2 = 1;
            if (ucb[b2] > ucb[b1]) swap(b1, b2);
            for (int a = 2; a < 4; ++a) {
                if (ucb[a] > ucb[b1]) { b2 = b1; b1 = a; }
                else if (ucb[a] > ucb[b2]) { b2 = a; }
            }
            run_arm[b1] = run_arm[b2] = true;
        }

        size_t sz_before = best_defs.size();
        if (run_arm[0]) {
            vector<Int> nodes;
            nodes.reserve(defs.size());
            for (const auto &kv : defs) nodes.push_back(kv.first);
            sort(nodes.begin(), nodes.end());
            shuffle(nodes.begin(), nodes.end(), rng);
            for (Int root : nodes) {
                if (!defs.count(root)) continue;
                try_destroy_and_rebuild({root});
            }
            arm_pulls[0] += 1.0; arm_gain[0] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[1]) {
            vector<Int> cur_nodes;
            for (const auto &kv : defs) cur_nodes.push_back(kv.first);
            sort(cur_nodes.begin(), cur_nodes.end());
            shuffle(cur_nodes.begin(), cur_nodes.end(), rng);
            size_t pair_budget = min<size_t>(cur_nodes.size(), 60);
            for (size_t i = 0; i + 1 < pair_budget; i += 2) {
                Int u = cur_nodes[i], v = cur_nodes[i + 1];
                if (defs.count(u) && defs.count(v)) try_destroy_and_rebuild({u, v});
            }
            arm_pulls[1] += 1.0; arm_gain[1] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[2]) {
            vector<Int> su;
            for (Int t : targets) if (!sset.count(t) && defs.count(t)) su.push_back(t);
            sort(su.begin(), su.end());
            su.erase(unique(su.begin(), su.end()), su.end());
            for (size_t ci = 0; ci + 1 < su.size() && ci < 16; ++ci) {
                Int t1 = su[ci], t2 = su[ci + 1];
                if (!defs.count(t1) || !defs.count(t2)) continue;
                unordered_map<Int, unordered_set<Int>> umap;
                for (const auto &kv : defs) {
                    umap[kv.second.a].insert(kv.first);
                    umap[kv.second.b].insert(kv.first);
                }
                unordered_set<Int> cback = {t1, t2};
                bool chg = true;
                while (chg && cback.size() <= 24) {
                    chg = false;
                    vector<Int> cur_c(cback.begin(), cback.end());
                    sort(cur_c.begin(), cur_c.end());
                    for (Int v : cur_c) {
                        if (!defs.count(v)) continue;
                        for (Int par : {defs.at(v).a, defs.at(v).b}) {
                            if (!sset.count(par) && !cback.count(par) && defs.count(par)) {
                                bool all_in = true;
                                for (Int u : umap[par]) if (!cback.count(u)) { all_in = false; break; }
                                if (all_in) { cback.insert(par); chg = true; if (cback.size() > 24) break; }
                            }
                        }
                        if (cback.size() > 24) break;
                    }
                }
                if (cback.size() > 2 && cback.size() <= 24) {
                    unordered_set<Int> cpool = sset;
                    for (const auto &kv : defs) if (!cback.count(kv.first)) cpool.insert(kv.first);
                    vector<Int> sp(cpool.begin(), cpool.end());
                    sort(sp.begin(), sp.end());
                    if (sp.size() > 48) sp.resize(48);
                    unordered_map<Int, vector<OpNode>> bhits;
                    for (Int mt : {t1, t2}) {
                        for (Int a : sp) {
                            if (mt > a) bhits[mt - a].push_back({'+', mt, mt - a, a});
                            if (mt <= limit - a) bhits[mt + a].push_back({'-', mt, mt + a, a});
                            if (a > 1 && mt % a == 0) bhits[mt / a].push_back({'*', mt, mt / a, a});
                            if (a > 0 && mt <= limit / a) bhits[mt * a].push_back({'/', mt, mt * a, a});
                        }
                    }
                    vector<Int> bh_keys;
                    for (const auto &bh : bhits) bh_keys.push_back(bh.first);
                    sort(bh_keys.begin(), bh_keys.end());
                    for (Int bhk : bh_keys) {
                        const auto &bh_vec = bhits[bhk];
                        if (bh_vec.size() >= 2 && cpool.count(bhk) && bh_vec.size() < cback.size()) {
                            auto bak = defs;
                            for (Int r : cback) defs.erase(r);
                            for (const auto &opn : bh_vec) defs[opn.val] = opn;
                            if (!has_cycle_defs(sset, defs)) {
                                auto pruned = prune_dead_nodes(sset, unmet, defs);
                                if (pruned.size() <= bak.size()) {
                                    defs = move(pruned);
                                    if (defs.size() < best_defs.size()) best_defs = defs;
                                    break;
                                }
                            }
                            defs = move(bak);
                        }
                    }
                }
            }
            arm_pulls[2] += 1.0; arm_gain[2] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }

        sz_before = best_defs.size();
        if (run_arm[3]) {
            unordered_map<Int, vector<pair<Int, Int>>> by_fac;
            for (const auto &kv : defs) {
                if (kv.second.op == '*') {
                    by_fac[kv.second.a].push_back({kv.second.b, kv.first});
                    if (kv.second.b != kv.second.a) by_fac[kv.second.b].push_back({kv.second.a, kv.first});
                }
            }
            vector<Int> fac_keys;
            for (const auto &fk : by_fac) fac_keys.push_back(fk.first);
            sort(fac_keys.begin(), fac_keys.end());
            for (Int xf : fac_keys) {
                auto ps = by_fac[xf];
                sort(ps.begin(), ps.end());
                if (xf <= 1 || ps.size() < 2) continue;
                bool applied = false;
                for (size_t i = 0; i < ps.size() && !applied; ++i) {
                    for (size_t j = i + 1; j < ps.size() && !applied; ++j) {
                        Int c1 = ps[i].first, v1 = ps[i].second;
                        Int c2 = ps[j].first, v2 = ps[j].second;
                        for (int mode = 0; mode < 2; ++mode) {
                            Int tv = (mode == 0) ? (v1 + v2) : (v1 > v2 ? v1 - v2 : v2 - v1);
                            Int cn = (mode == 0) ? (c1 + c2) : (c1 > c2 ? c1 - c2 : c2 - c1);
                            if (tv <= 0 || cn <= 0 || cn == tv || !defs.count(tv)) continue;
                            if (BigInt(xf) * BigInt(cn) != BigInt(tv) || cn > limit) continue;
                            auto bak = defs;
                            if (!sset.count(cn) && !defs.count(cn)) {
                                Int ca = (mode == 0) ? c1 : (c1 > c2 ? c1 : c2);
                                Int cb = (mode == 0) ? c2 : (c1 > c2 ? c2 : c1);
                                defs[cn] = {mode == 0 ? '+' : '-', cn, ca, cb};
                            }
                            defs[tv] = {'*', tv, xf, cn};
                            if (!has_cycle_defs(sset, defs)) {
                                auto pruned = prune_dead_nodes(sset, unmet, defs);
                                if (pruned.size() <= bak.size()) {
                                    defs = move(pruned);
                                    if (defs.size() < best_defs.size()) best_defs = defs;
                                    applied = true; break;
                                }
                            }
                            defs = move(bak);
                        }
                    }
                }
            }
            vector<pair<Int, pair<Int, Int>>> sq_nodes;
            for (const auto &kv : defs) {
                if (kv.second.op == '*' && kv.second.a == kv.second.b) sq_nodes.push_back({kv.first, {kv.second.a, kv.second.b}});
            }
            if (sq_nodes.size() >= 2) {
                vector<Int> def_keys;
                for (const auto &kv : defs) def_keys.push_back(kv.first);
                sort(def_keys.begin(), def_keys.end());
                for (Int tv : def_keys) {
                    if (defs[tv].op != '-') continue;
                    Int sq1 = defs[tv].a, sq2 = defs[tv].b;
                    if (!defs.count(sq1) || !defs.count(sq2)) continue;
                    if (defs[sq1].op == '*' && defs[sq1].a == defs[sq1].b && defs[sq2].op == '*' && defs[sq2].a == defs[sq2].b) {
                        Int a = defs[sq1].a, b = defs[sq2].a;
                        if (a > b && a <= limit - b && BigInt(a + b) * BigInt(a - b) == BigInt(tv)) {
                            auto bak = defs;
                            if (!sset.count(a + b) && !defs.count(a + b)) defs[a + b] = {'+', a + b, a, b};
                            if (!sset.count(a - b) && !defs.count(a - b)) defs[a - b] = {'-', a - b, a, b};
                            defs[tv] = {'*', tv, a + b, a - b};
                            if (!has_cycle_defs(sset, defs)) {
                                auto pruned = prune_dead_nodes(sset, unmet, defs);
                                if (pruned.size() < bak.size()) {
                                    defs = move(pruned);
                                    if (defs.size() < best_defs.size()) best_defs = defs;
                                    break;
                                }
                            }
                            defs = move(bak);
                        }
                    }
                }
            }
            arm_pulls[3] += 1.0; arm_gain[3] += double(sz_before > best_defs.size() ? sz_before - best_defs.size() : 0);
        }
    }

    vector<OpNode> out;
    out.reserve(best_defs.size());
    for (const auto &kv : best_defs) out.push_back(kv.second);
    sort(out.begin(), out.end(), [](const OpNode &x, const OpNode &y) { return x.val < y.val; });
    return out;
}


// ==============================================================================
// Phase 2 & 3: PRE_MINE (Smooth-Neighbor + LLL + Super-Multiple) & BUSTLE
// ==============================================================================
static inline Int mul_mod_u64(Int a, Int b, Int m) {
    return (Int)(((__uint128_t)a * (__uint128_t)b) % m);
}

static Int pow_mod_u64(Int base, Int exp, Int m) {
    Int res = 1 % m;
    base %= m;
    while (exp > 0) {
        if (exp & 1) res = mul_mod_u64(res, base, m);
        base = mul_mod_u64(base, base, m);
        exp >>= 1;
    }
    return res;
}

static bool is_prime_u64(Int n) {
    if (n < 2) return false;
    static const Int small_p[] = {2,3,5,7,11,13,17,19,23,29,31,37};
    for (Int p : small_p) {
        if (n == p) return true;
        if (n % p == 0) return false;
    }
    Int d = n - 1, s = 0;
    while ((d & 1) == 0) { d >>= 1; ++s; }
    for (Int a : {2ULL, 325ULL, 9375ULL, 28178ULL, 450775ULL, 9780504ULL, 1795265022ULL}) {
        if (a % n == 0) continue;
        Int x = pow_mod_u64(a, d, n);
        if (x == 1 || x == n - 1) continue;
        bool comp = true;
        for (Int r = 1; r < s; ++r) {
            x = mul_mod_u64(x, x, n);
            if (x == n - 1) { comp = false; break; }
        }
        if (comp) return false;
    }
    return true;
}

static Int pollard_rho_bounded(Int n, int max_iters = 2000) {
    if ((n & 1) == 0) return 2;
    if (is_prime_u64(n)) return n;
    for (Int c = 1; c <= 5; ++c) {
        Int x = 2 + c, y = 2 + c, d = 1;
        auto f = [&](Int v) { return (mul_mod_u64(v, v, n) + c) % n; };
        for (int it = 0; it < max_iters && d == 1; ++it) {
            x = f(x);
            y = f(f(y));
            Int diff = x > y ? x - y : y - x;
            d = std::gcd(diff, n);
        }
        if (d > 1 && d < n) return d;
    }
    return n;
}

static vector<Int> pre_mine_seeds(const vector<Int>& starts, const vector<Int>& targets, Int limit) {
    unordered_map<Int, int> seed_score;
    unordered_set<Int> sset(starts.begin(), starts.end());

    // 1. Small primes sieve <= 1000
    static vector<int> primes;
    if (primes.empty()) {
        vector<bool> is_p(1001, true);
        for (int i = 2; i <= 1000; ++i) if (is_p[i]) {
            primes.push_back(i);
            for (int j = i * i; j <= 1000; j += i) is_p[j] = false;
        }
    }

    // Smooth-neighbor factoring: T_i +/- k for k in [-32, 32]
    for (Int t : targets) {
        unordered_set<Int> seen_for_t;
        for (int k = -32; k <= 32; ++k) {
            if (k < 0 && t <= (Int)(-k)) continue;
            if (k > 0 && t > limit - (Int)k) continue;
            Int val = (k >= 0) ? (t + (Int)k) : (t - (Int)(-k));
            if (val < 2) continue;
            Int rem = val;
            for (int p : primes) {
                if ((Int)p * (Int)p > rem) break;
                if (rem % p == 0) {
                    Int pe = 1;
                    while (rem % p == 0) { rem /= p; pe *= p; }
                    if (pe >= 16 && pe <= limit && !sset.count(pe) && seen_for_t.insert(pe).second) {
                        seed_score[pe] += (k == 0 ? 5 : 2);
                    }
                }
            }
            if (rem > 1000 && rem <= 1000000000ULL) {
                if (seen_for_t.insert(rem).second) seed_score[rem] += (k == 0 ? 6 : 3);
            } else if (rem > 1000000000ULL) {
                Int f = pollard_rho_bounded(rem, 1500);
                if (f > 1000 && f <= 1000000000ULL && seen_for_t.insert(f).second) {
                    seed_score[f] += (k == 0 ? 5 : 2);
                }
                Int f2 = rem / f;
                if (f2 > 1000 && f2 <= 1000000000ULL && seen_for_t.insert(f2).second) {
                    seed_score[f2] += (k == 0 ? 5 : 2);
                }
            }
        }
    }

    // 2. Divisive Super-Multiple Hubs: T_i / T_j ~ p / q (p, q <= 32)
    int nt = (int)targets.size();
    for (int i = 0; i < nt; ++i) {
        for (int j = i + 1; j < nt; ++j) {
            Int a = targets[i], b = targets[j];
            if (a == 0 || b == 0) continue;
            Int g = std::gcd(a, b);
            if (g >= 16 && g <= limit && !sset.count(g)) seed_score[g] += 4;
            if (b > a && b / a <= 32) {
                Int q = b / a;
                if (q >= 2 && q <= 32) {
                    Int diff = b - q * a;
                    if (diff > 0 && diff <= 1000000ULL && !sset.count(diff)) seed_score[diff] += 3;
                }
            }
        }
    }

    // 3. 80-bit long double LLL on up to 10 targets for small-coefficient linear relations
    int m = min(nt, 10);
    if (m >= 2) {
        int dim = m + 1;
        vector<vector<long double>> B(m, vector<long double>(dim, 0.0L));
        long double W = 1e-12L;
        for (int i = 0; i < m; ++i) {
            B[i][i] = 1.0L;
            B[i][m] = (long double)targets[i] * W;
        }
        auto dot = [&](const vector<long double>& u, const vector<long double>& v) {
            long double s = 0.0L;
            for (int k = 0; k < dim; ++k) s += u[k] * v[k];
            return s;
        };
        for (int iter = 0; iter < 60; ++iter) {
            vector<vector<long double>> ortho(m, vector<long double>(dim, 0.0L));
            vector<vector<long double>> mu(m, vector<long double>(m, 0.0L));
            vector<long double> norm2(m, 0.0L);
            for (int i = 0; i < m; ++i) {
                ortho[i] = B[i];
                for (int j = 0; j < i; ++j) {
                    if (norm2[j] > 1e-18L) {
                        mu[i][j] = dot(B[i], ortho[j]) / norm2[j];
                        for (int k = 0; k < dim; ++k) ortho[i][k] -= mu[i][j] * ortho[j][k];
                    }
                }
                norm2[i] = dot(ortho[i], ortho[i]);
            }
            bool swapped = false;
            for (int i = 1; i < m; ++i) {
                for (int j = i - 1; j >= 0; --j) {
                    long double q = roundl(mu[i][j]);
                    if (fabsl(q) >= 1.0L) {
                        for (int k = 0; k < dim; ++k) B[i][k] -= q * B[j][k];
                    }
                }
                if (norm2[i] < (0.99L - mu[i][i-1] * mu[i][i-1]) * norm2[i-1]) {
                    swap(B[i], B[i-1]);
                    swapped = true;
                    break;
                }
            }
            if (!swapped) break;
        }
        for (int i = 0; i < m; ++i) {
            __int128 acc = 0;
            bool ok_c = true;
            for (int j = 0; j < m; ++j) {
                long long c = llroundl(B[i][j]);
                if (llabs(c) > 64) { ok_c = false; break; }
                acc += (__int128)c * (__int128)targets[j];
            }
            if (ok_c) {
                __int128 av = acc < 0 ? -acc : acc;
                if (av >= 2 && av <= (__int128)limit) {
                    Int cand = (Int)av;
                    if (!sset.count(cand)) seed_score[cand] += 4;
                }
            }
        }
    }

    vector<pair<int, Int>> ranked;
    ranked.reserve(seed_score.size());
    for (auto &kv : seed_score) {
        if (kv.second >= 2 && kv.first >= 2 && kv.first <= limit && !sset.count(kv.first)) {
            ranked.push_back({-kv.second, kv.first});
        }
    }
    sort(ranked.begin(), ranked.end());
    vector<Int> out;
    for (int i = 0; i < min((int)ranked.size(), 24); ++i) out.push_back(ranked[i].second);
    return out;
}

static vector<vector<OpNode>> bustle_value_set_search(
    const vector<Int>& starts,
    const vector<Int>& targets,
    const vector<Int>& seeds,
    Int limit,
    int max_ms,
    int top_k
) {
    auto t0 = chrono::steady_clock::now();
    unordered_set<Int> tset(targets.begin(), targets.end());
    vector<Int> frontier = starts;
    unordered_set<Int> known(starts.begin(), starts.end());
    vector<OpNode> base_ops;
    // Also add 1 if reachable
    if (!starts.empty() && !known.count(1)) {
        known.insert(1);
        frontier.push_back(1);
        base_ops.push_back({'/', 1, starts[0], starts[0]});
    }
    for (Int s : seeds) {
        if (frontier.size() < 64 && s >= 2 && s <= limit && !known.count(s)) {
            // Only add seeds directly reachable in 1 op from starts, or keep as scoring anchors
            for (Int a : starts) {
                for (char op : {'+', '-', '*', '/'}) {
                    Int out = 0;
                    if (safe_apply_op(op, a, s, limit, out)) break;
                }
            }
        }
    }

    struct Cand {
        double score;
        OpNode op;
    };
    vector<OpNode> trace_ops = base_ops;
    unordered_set<Int> hit_targets;
    for (Int s : starts) if (tset.count(s)) hit_targets.insert(s);

    // Greedy-stochastic BUSTLE rounds with 48-register live-frontier penalty
    std::mt19937_64 rng(42);
    for (int round = 0; round < 180; ++round) {
        auto now = chrono::steady_clock::now();
        if (chrono::duration_cast<chrono::milliseconds>(now - t0).count() >= max_ms) break;
        if (hit_targets.size() == tset.size()) break;

        vector<Cand> cands;
        int nf = (int)frontier.size();
        for (int i = 0; i < nf; ++i) {
            for (int j = 0; j <= i; ++j) {
                Int a = frontier[i], b = frontier[j];
                for (char op : {'+', '*', '-', '/'}) {
                    Int v = 0;
                    if (!safe_apply_op(op, a, b, limit, v)) {
                        if (op == '-' || op == '/') {
                            if (!safe_apply_op(op, b, a, limit, v)) continue;
                            swap(a, b);
                        } else continue;
                    }
                    if (known.count(v)) continue;
                    double sc = 0.0;
                    if (tset.count(v)) sc += 1e9;
                    Int best_diff = limit;
                    for (Int t : targets) {
                        if (hit_targets.count(t)) continue;
                        Int diff = t > v ? t - v : v - t;
                        if (diff < best_diff) best_diff = diff;
                        if (diff <= 64) sc += 5000.0 / (1.0 + (double)diff);
                        if (v > 1 && t % v <= 64) sc += 200.0;
                        if (v > t && t > 1 && v % t == 0) sc += 300.0;
                        Int g = std::gcd(v, t);
                        if (g > 1024) sc += 150.0 * log2((double)g);
                    }
                    sc -= 10.0 * log2((double)best_diff + 1.0);
                    if (nf > 40) sc -= 50.0 * (nf - 40);
                    cands.push_back({sc, {op, v, a, b}});
                    if (op == '-' || op == '/') { a = frontier[i]; b = frontier[j]; }
                }
            }
        }
        if (cands.empty()) break;
        sort(cands.begin(), cands.end(), [](const Cand& x, const Cand& y){ return x.score > y.score; });
        int pick_idx = 0;
        if (cands.size() > 1 && cands[0].score < 1e8) {
            int k_pool = min((int)cands.size(), 4);
            pick_idx = (int)(rng() % k_pool);
        }
        OpNode chosen = cands[pick_idx].op;
        known.insert(chosen.val);
        trace_ops.push_back(chosen);
        if (tset.count(chosen.val)) hit_targets.insert(chosen.val);
        if (frontier.size() < 64) {
            frontier.push_back(chosen.val);
        } else {
            // Keep starts + targets + most recent
            frontier[min((int)starts.size() + (round % (64 - (int)starts.size())), 63)] = chosen.val;
        }
    }
    vector<vector<OpNode>> out;
    if (!trace_ops.empty()) out.push_back(move(trace_ops));
    return out;
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        istringstream iss(line);
        string cmd; iss >> cmd;
        if (cmd == "SOUPER_PROG") {
            Int limit; int nreg, ns, nt, L;
            iss >> limit >> nreg >> ns >> nt >> L;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            unordered_set<Int> tset(targets.begin(), targets.end());
            struct PIns { char op; int i, j, d; };
            vector<PIns> prog(L);
            for (int idx = 0; idx < L; ++idx) iss >> prog[idx].op >> prog[idx].i >> prog[idx].j >> prog[idx].d;
            bool changed = true;
            int passes = 0;
            while (changed && passes < 3) {
                changed = false; passes++;
                for (int w : {3, 4, 5, 6, 8}) {
                    size_t k = 0;
                    while (k + size_t(w) <= prog.size()) {
                        vector<Int> reg(nreg, 0);
                        for (int idx = 0; idx < ns && idx < nreg; ++idx) reg[idx] = starts[idx];
                        unordered_set<Int> seen_before(starts.begin(), starts.end());
                        for (size_t idx = 0; idx < k; ++idx) {
                            Int out = 0;
                            if (!safe_apply_op(prog[idx].op, reg[prog[idx].i], reg[prog[idx].j], limit, out)) { out = 0; }
                            reg[prog[idx].d] = out; seen_before.insert(out);
                        }
                        vector<Int> reg_in = reg;
                        unordered_set<Int> seen_slice;
                        for (size_t idx = k; idx < k + size_t(w); ++idx) {
                            Int out = 0;
                            if (!safe_apply_op(prog[idx].op, reg[prog[idx].i], reg[prog[idx].j], limit, out)) { out = 0; }
                            reg[prog[idx].d] = out; seen_slice.insert(out);
                        }
                        vector<bool> written_after(nreg, false), lo_flag(nreg, false);
                        for (size_t idx = k + size_t(w); idx < prog.size(); ++idx) {
                            if (!written_after[prog[idx].i]) lo_flag[prog[idx].i] = true;
                            if (!written_after[prog[idx].j]) lo_flag[prog[idx].j] = true;
                            written_after[prog[idx].d] = true;
                        }
                        vector<pair<int, Int>> must_prod;
                        vector<bool> keep(nreg, false);
                        vector<int> scratch;
                        for (int r = 0; r < nreg; ++r) {
                            if (lo_flag[r] && reg[r] > 0) {
                                if (reg_in[r] == reg[r]) keep[r] = true;
                                else must_prod.push_back({r, reg[r]});
                            } else if (!lo_flag[r]) {
                                scratch.push_back(r);
                            }
                        }
                        set<Int> needed;
                        for (Int v : seen_slice) if (tset.count(v) && !seen_before.count(v)) needed.insert(v);
                        for (auto &kv : must_prod) needed.insert(kv.second);
                        vector<PIns> rep; bool got_rep = false;
                        if (needed.empty()) {
                            bool all_ok = true;
                            for (int r = 0; r < nreg; ++r) if (lo_flag[r] && reg_in[r] != reg[r]) { all_ok = false; break; }
                            if (all_ok) got_rep = true;
                        } else if (must_prod.size() <= 1 && needed.size() == 1 && w >= 2) {
                            Int tv = *needed.begin();
                            int dst = must_prod.empty() ? (scratch.empty() ? -1 : scratch[0]) : must_prod[0].first;
                            if (dst >= 0 && !keep[dst]) {
                                unordered_map<Int, int> v2r; vector<Int> vals;
                                for (int r = 0; r < nreg; ++r) if (reg_in[r] > 0 && !v2r.count(reg_in[r])) { v2r[reg_in[r]] = r; vals.push_back(reg_in[r]); }
                                for (Int a : vals) {
                                    int ra = v2r[a];
                                    if (tv > a && v2r.count(tv - a)) { rep.push_back({'+', ra, v2r[tv - a], dst}); got_rep = true; break; }
                                    if (a > tv && v2r.count(a - tv)) { rep.push_back({'-', ra, v2r[a - tv], dst}); got_rep = true; break; }
                                    if (a > 0 && tv % a == 0 && v2r.count(tv / a)) { rep.push_back({'*', ra, v2r[tv / a], dst}); got_rep = true; break; }
                                    if (tv > 0 && a % tv == 0 && v2r.count(a / tv)) { rep.push_back({'/', ra, v2r[a / tv], dst}); got_rep = true; break; }
                                }
                            }
                        }
                        if (got_rep && rep.size() < size_t(w)) {
                            prog.erase(prog.begin() + k, prog.begin() + k + w);
                            prog.insert(prog.begin() + k, rep.begin(), rep.end());
                            changed = true; continue;
                        }
                        k++;
                    }
                }
            }
            cout << prog.size();
            for (const auto &ins : prog) cout << " " << ins.op << " " << ins.i << " " << ins.j << " " << ins.d;
            cout << "\n" << flush;
        } else if (cmd == "SOUPER_WIN") {
            Int limit; int nreg, w, n_def, n_lo, n_st;
            iss >> limit >> nreg >> w >> n_def >> n_lo >> n_st;
            vector<Int> reg_in(nreg, 0);
            for (int i = 0; i < n_def; ++i) { int r; Int v; iss >> r >> v; if (r >= 0 && r < nreg) reg_in[r] = v; }
            vector<pair<int, Int>> live_out(n_lo);
            for (int i = 0; i < n_lo; ++i) iss >> live_out[i].first >> live_out[i].second;
            vector<Int> st(n_st);
            for (int i = 0; i < n_st; ++i) iss >> st[i];
            vector<bool> keep(nreg, false), is_lo(nreg, false);
            vector<pair<int, Int>> must_prod;
            for (auto &kv : live_out) {
                if (kv.first >= 0 && kv.first < nreg) {
                    is_lo[kv.first] = true;
                    if (reg_in[kv.first] == kv.second) keep[kv.first] = true;
                    else must_prod.push_back(kv);
                }
            }
            vector<int> scratch;
            for (int r = 0; r < nreg; ++r) if (!is_lo[r]) scratch.push_back(r);
            unordered_map<Int, int> v2r;
            vector<Int> vals;
            for (int r = 0; r < nreg; ++r) if (reg_in[r] > 0 && !v2r.count(reg_in[r])) { v2r[reg_in[r]] = r; vals.push_back(reg_in[r]); }
            set<Int> needed(st.begin(), st.end());
            for (auto &kv : must_prod) needed.insert(kv.second);
            vector<OpNode> ans;
            bool ok_ans = false;
            if (needed.empty()) { ok_ans = true; }
            else if (w >= 2 && must_prod.size() <= 1 && needed.size() == 1) {
                Int tv = *needed.begin();
                int dst = must_prod.empty() ? (scratch.empty() ? -1 : scratch[0]) : must_prod[0].first;
                if (dst >= 0 && !keep[dst]) {
                    for (Int a : vals) {
                        int ra = v2r[a];
                        if (tv > a && v2r.count(tv - a)) { ans.push_back({'+', dst, ra, v2r[tv - a]}); ok_ans = true; break; }
                        if (a > tv && v2r.count(a - tv)) { ans.push_back({'-', dst, ra, v2r[a - tv]}); ok_ans = true; break; }
                        if (a > 0 && tv % a == 0 && v2r.count(tv / a)) { ans.push_back({'*', dst, ra, v2r[tv / a]}); ok_ans = true; break; }
                        if (tv > 0 && a % tv == 0 && v2r.count(a / tv)) { ans.push_back({'/', dst, ra, v2r[a / tv]}); ok_ans = true; break; }
                    }
                    if (!ok_ans && w >= 3 && !scratch.empty()) {
                        unordered_map<Int, OpNode> one;
                        size_t cap = min<size_t>(vals.size(), 40);
                        for (size_t i = 0; i < cap; ++i) {
                            Int a = vals[i]; int ra = v2r[a];
                            for (size_t j = 0; j <= i; ++j) {
                                Int b = vals[j]; int rb = v2r[b]; Int out = 0;
                                for (char op : {'+', '-', '*', '/'}) {
                                    if (safe_apply_op(op, a, b, limit, out) && !v2r.count(out) && !one.count(out)) one[out] = {op, out, ra, rb};
                                    if ((op == '-' || op == '/') && safe_apply_op(op, b, a, limit, out) && !v2r.count(out) && !one.count(out)) one[out] = {op, out, rb, ra};
                                }
                            }
                        }
                        auto find_tmp = [&](int ra_in, int oa, int ob) -> int {
                            for (int sr : scratch) if (sr != dst && sr != ra_in && sr != oa && sr != ob && !keep[sr]) return sr;
                            return -1;
                        };
                        for (Int a : vals) {
                            int ra = v2r[a];
                            if (tv > a && one.count(tv - a)) { auto o = one[tv - a]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'+', dst, tmp, ra}); ok_ans = true; break; } }
                            if (a > tv && one.count(a - tv)) { auto o = one[a - tv]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'-', dst, ra, tmp}); ok_ans = true; break; } }
                            if (a > 1 && tv % a == 0 && one.count(tv / a)) { auto o = one[tv / a]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'*', dst, tmp, ra}); ok_ans = true; break; } }
                            if (tv > 0 && a > tv && a % tv == 0 && one.count(a / tv)) { auto o = one[a / tv]; int tmp = find_tmp(ra, o.a, o.b); if (tmp >= 0) { ans.push_back({o.op, tmp, o.a, o.b}); ans.push_back({'/', dst, ra, tmp}); ok_ans = true; break; } }
                        }
                    }
                }
            }
            if (!ok_ans) cout << "-1\n" << flush;
            else {
                cout << ans.size();
                for (const auto &ins : ans) cout << " " << ins.op << " " << ins.a << " " << ins.b << " " << ins.val;
                cout << "\n" << flush;
            }
        } else if (cmd == "JOINT_MITM") {
            Int limit; int ns, nt;
            iss >> limit >> ns >> nt;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            set<Int> sset(starts.begin(), starts.end());
            vector<Int> avail = starts;
            set<Int> seen_a(starts.begin(), starts.end());
            vector<OpNode> avail_recs;
            if (!seen_a.count(1) && !starts.empty()) {
                seen_a.insert(1); avail.push_back(1);
                avail_recs.push_back({'/', 1, starts[0], starts[0]});
            }
            for (int d = 0; d < 2 && avail.size() < 64; ++d) {
                size_t cur_n = avail.size();
                for (size_t i = 0; i < cur_n && avail.size() < 64; ++i) {
                    for (size_t j = 0; j <= i && avail.size() < 64; ++j) {
                        Int a = avail[i], b = avail[j], out = 0;
                        for (char op : {'+', '-', '*', '/'}) {
                            if (safe_apply_op(op, a, b, limit, out) && out <= 4096 && !seen_a.count(out)) {
                                seen_a.insert(out); avail.push_back(out);
                                avail_recs.push_back({op, out, a, b});
                            }
                            if ((op == '-' || op == '/') && safe_apply_op(op, b, a, limit, out) && out <= 4096 && !seen_a.count(out)) {
                                seen_a.insert(out); avail.push_back(out);
                                avail_recs.push_back({op, out, b, a});
                            }
                        }
                    }
                }
            }
            unordered_map<Int, int> hit_cnt;
            unordered_map<Int, vector<OpNode>> hit_edges;
            auto add_rev = [&](Int cur, unordered_set<Int> &out_set, bool record_edge) {
                for (Int a : avail) {
                    auto rec = [&](Int h, char op, Int lx, Int rx) {
                        out_set.insert(h);
                        if (record_edge && hit_edges[h].size() < 32) hit_edges[h].push_back({op, cur, lx, rx});
                    };
                    if (cur > a) rec(cur - a, '+', cur - a, a);
                    if (cur <= limit - a) rec(cur + a, '-', cur + a, a);
                    if (a > cur) rec(a - cur, '-', a, a - cur);
                    if (a > 1 && cur % a == 0) rec(cur / a, '*', cur / a, a);
                    if (a > 0 && cur <= limit / a) rec(cur * a, '/', cur * a, a);
                    if (cur > 1 && a > cur && a % cur == 0) rec(a / cur, '/', a, a / cur);
                }
            };
            for (Int t : targets) {
                if (sset.count(t)) continue;
                unordered_set<Int> d1, d2;
                add_rev(t, d1, true);
                vector<Int> d1_sorted(d1.begin(), d1.end());
                sort(d1_sorted.begin(), d1_sorted.end());
                for (Int h : d1_sorted) {
                    hit_cnt[h]++;
                    if (d2.size() < 512) add_rev(h, d2, false);
                }
                for (Int h : d2) if (!d1.count(h)) hit_cnt[h]++;
            }
            vector<pair<int, Int>> ranked;
            for (const auto &kv : hit_cnt) {
                if (kv.second >= 2 && !sset.count(kv.first) && kv.first > 1 && kv.first <= limit) {
                    ranked.push_back({kv.second, kv.first});
                }
            }
            sort(ranked.begin(), ranked.end(), [](const auto &x, const auto &y) {
                if (x.first != y.first) return x.first > y.first;
                return x.second < y.second;
            });
            int out_n = min<int>(8, int(ranked.size()));
            vector<OpNode> sub_edges = avail_recs;
            for (int i = 0; i < out_n; ++i) {
                Int h = ranked[i].second;
                if (hit_edges.count(h)) {
                    for (const auto &e : hit_edges[h]) sub_edges.push_back(e);
                }
            }
            cout << out_n;
            for (int i = 0; i < out_n; ++i) cout << " " << ranked[i].second;
            cout << " " << sub_edges.size();
            for (const auto &e : sub_edges) cout << " " << e.op << " " << e.a << " " << e.b << " " << e.val;
            cout << "\n" << flush;
        } else if (cmd == "PING") {
            cout << "PONG\n" << flush;
        } else if (cmd == "SOLVE_FULL") {
            Int limit; int nregs, width, luby, ns, nt, nseeds;
            iss >> limit >> nregs >> width >> luby >> ns >> nt >> nseeds;
            PuzzleSolver p(limit, nregs, width);
            p.starts.resize(ns); p.targets.resize(nt); p.extra_seeds.resize(nseeds);
            for (auto &x : p.starts) iss >> x;
            for (auto &x : p.targets) iss >> x;
            for (auto &x : p.extra_seeds) iss >> x;
            try {
                p.solve_full();
                p.luby_local_refine(luby);
                auto prog = p.compile();
                cout << prog.size();
                for (const auto &ins : prog) cout << " " << char(ins[0]) << " " << ins[1] << " " << ins[2] << " " << ins[3];
                cout << "\n" << flush;
            } catch (...) {
                cout << "0\n" << flush;
            }
        } else if (cmd == "BEAM_TOPK") {
            Int limit; int nregs, width, top_k, ns, nt, nseeds;
            iss >> limit >> nregs >> width >> top_k >> ns >> nt >> nseeds;
            PuzzleSolver p(limit, nregs, width);
            p.starts.resize(ns); p.targets.resize(nt); p.extra_seeds.resize(nseeds);
            for (auto &x : p.starts) iss >> x;
            for (auto &x : p.targets) iss >> x;
            for (auto &x : p.extra_seeds) iss >> x;
            try {
                auto chains = p.beam_topk_chains(top_k);
                cout << chains.size();
                for (const auto &ch : chains) {
                    cout << " " << ch.size();
                    for (const auto &nd : ch) cout << " " << nd.op << " " << nd.a << " " << nd.b << " " << nd.val;
                }
                cout << "\n" << flush;
            } catch (...) {
                cout << "0\n" << flush;
            }
        } else if (cmd == "LS") {
            Int limit; int ns, nt, nd, sweeps, seed;
            iss >> limit >> ns >> nt >> nd >> sweeps >> seed;
            vector<Int> starts(ns), targets(nt);
            for (int i = 0; i < ns; ++i) iss >> starts[i];
            for (int i = 0; i < nt; ++i) iss >> targets[i];
            vector<OpNode> defs(nd);
            for (int i = 0; i < nd; ++i) {
                string ops; Int a, b, v;
                iss >> ops >> a >> b >> v;
                defs[i] = {ops[0], v, a, b};
            }
            auto res = value_graph_ls_cpp(starts, targets, move(defs), limit, sweeps, seed);
            cout << res.size();
            for (const auto &op : res) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            cout << "\n" << flush;
        } else if (cmd == "PRE_MINE") {
            Int limit; int ns, nt;
            iss >> limit >> ns >> nt;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            auto seeds = pre_mine_seeds(starts, targets, limit);
            cout << seeds.size();
            for (Int s : seeds) cout << " " << s;
            cout << "\n" << flush;
        } else if (cmd == "BUSTLE_SOLVE") {
            Int limit; int regs, max_ms, ns, nt, nseeds;
            iss >> limit >> regs >> max_ms >> ns >> nt >> nseeds;
            vector<Int> starts(ns), targets(nt), seeds(nseeds);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;
            for (auto &x : seeds) iss >> x;
            auto dags = bustle_value_set_search(starts, targets, seeds, limit, max_ms, 4);
            cout << dags.size();
            for (const auto &d : dags) {
                cout << " " << d.size();
                for (const auto &op : d) cout << " " << op.op << " " << op.a << " " << op.b << " " << op.val;
            }
            cout << "\n" << flush;
        } else if (cmd == "BFB_SOLVE") {
            Int limit; int nreg, width, max_depth, ns, nt;
            iss >> limit >> nreg >> width >> max_depth >> ns >> nt;
            vector<Int> starts(ns), targets(nt);
            for (auto &x : starts) iss >> x;
            for (auto &x : targets) iss >> x;

            struct RegIns { char op; int ra, rb, dst; };
            struct OneOp { char op; Int a, b; };
            struct BStep { char sgn; Int u_or_div, c; int kind; };
            struct BeamNode { double sc, csf; Int v; vector<BStep> path; };

            vector<RegIns> prog;
            vector<Int> reg_val(nreg, -1);
            unordered_map<Int, int> val_reg;
            unordered_set<Int> pinned_vals;
            bool ok_bfb = (nreg >= ns + 12);

            auto emit_ins = [&](char op, int ra, int rb, int dst) -> Int {
                Int va = reg_val[ra], vb = reg_val[rb], out = 0;
                if (!safe_apply_op(op, va, vb, limit, out)) { ok_bfb = false; return -1; }
                Int old = reg_val[dst];
                if (old >= 0) {
                    auto it = val_reg.find(old);
                    if (it != val_reg.end() && it->second == dst) val_reg.erase(it);
                }
                reg_val[dst] = out;
                val_reg[out] = dst;
                prog.push_back({op, ra, rb, dst});
                return out;
            };

            if (ok_bfb) {
                for (int i = 0; i < ns; ++i) {
                    reg_val[i] = starts[i];
                    val_reg[starts[i]] = i;
                    pinned_vals.insert(starts[i]);
                }
                int next_pin = ns;
                vector<pair<Int, OneOp>> base_rec = {
                    {1, {'/', starts[0], starts[0]}},
                    {2, {'+', 1, 1}}, {4, {'*', 2, 2}}, {8, {'*', 2, 4}},
                    {16, {'*', 4, 4}}, {64, {'*', 8, 8}}, {4096, {'*', 64, 64}},
                    {16777216LL, {'*', 4096, 4096}},
                    {281474976710656LL, {'*', 16777216LL, 16777216LL}}
                };
                for (const auto &br : base_rec) {
                    if (br.first <= limit && !val_reg.count(br.first) && next_pin < nreg - 12) {
                        if (val_reg.count(br.second.a) && val_reg.count(br.second.b)) {
                            emit_ins(br.second.op, val_reg[br.second.a], val_reg[br.second.b], next_pin);
                            if (!ok_bfb) break;
                            pinned_vals.insert(br.first);
                            next_pin++;
                        }
                    }
                }

                vector<Int> base_vals(pinned_vals.begin(), pinned_vals.end());
                sort(base_vals.begin(), base_vals.end());
                unordered_map<Int, OneOp> one_op, two_op;
                for (size_t i = 0; i < base_vals.size(); ++i) {
                    Int a = base_vals[i];
                    for (size_t j = 0; j <= i; ++j) {
                        Int b = base_vals[j];
                        for (char op : {'+', '-', '*'}) {
                            Int x = a, y = b, out = 0;
                            if (op == '-' && x < y) swap(x, y);
                            if (safe_apply_op(op, x, y, limit, out) && !pinned_vals.count(out) && !one_op.count(out)) {
                                one_op[out] = {op, x, y};
                            }
                        }
                    }
                }
                for (const auto &kv : one_op) {
                    Int a = kv.first;
                    if (a > 500000LL) continue;
                    for (Int b : base_vals) {
                        for (char op : {'+', '-', '*'}) {
                            Int x = a, y = b, out = 0;
                            if (op == '-' && x < y) swap(x, y);
                            if (safe_apply_op(op, x, y, limit, out) && out >= 7 && out <= 500000LL &&
                                !pinned_vals.count(out) && !one_op.count(out) && !two_op.count(out)) {
                                two_op[out] = {op, x, y};
                                if (two_op.size() >= 1200) break;
                            }
                        }
                        if (two_op.size() >= 1200) break;
                    }
                    if (two_op.size() >= 1200) break;
                }
                if (width < 64) width = 64;

                vector<Int> divs, offs;
                offs.push_back(0);
                for (Int v : pinned_vals) {
                    if (v >= 7 && v <= 20000000LL) divs.push_back(v);
                    offs.push_back(v);
                }
                for (const auto &kv : one_op) {
                    if (kv.first >= 7 && kv.first <= 20000000LL) divs.push_back(kv.first);
                    offs.push_back(kv.first);
                }
                for (const auto &kv : two_op) {
                    divs.push_back(kv.first);
                }
                sort(divs.rbegin(), divs.rend());
                sort(offs.begin(), offs.end());
                vector<vector<pair<Int, Int>>> mod_buckets(divs.size());
                for (size_t di = 0; di < divs.size(); ++di) {
                    Int dv = divs[di];
                    mod_buckets[di].reserve(offs.size());
                    for (Int c : offs) mod_buckets[di].push_back({c % dv, c});
                    sort(mod_buckets[di].begin(), mod_buckets[di].end());
                }

                int acc_r = next_pin++;
                int lru_clock = 0;
                vector<int> last_used(nreg, 0);

                auto alloc_reg = [&](int p1, int p2, int p3) -> int {
                    for (int r = next_pin; r < nreg; ++r) {
                        if (reg_val[r] < 0 && r != p1 && r != p2 && r != p3) return r;
                    }
                    int best_r = -1, best_t = 1e9;
                    for (int r = next_pin; r < nreg; ++r) {
                        if (r != p1 && r != p2 && r != p3 && last_used[r] < best_t) {
                            best_t = last_used[r]; best_r = r;
                        }
                    }
                    return best_r;
                };

                function<int(Int, int, int, int)> ensure_val = [&](Int v, int p1, int p2, int p3) -> int {
                    lru_clock++;
                    auto it = val_reg.find(v);
                    if (it != val_reg.end()) {
                        last_used[it->second] = lru_clock;
                        return it->second;
                    }
                    const OneOp *rec = nullptr;
                    auto it2 = one_op.find(v);
                    if (it2 != one_op.end()) rec = &it2->second;
                    else {
                        auto it3 = two_op.find(v);
                        if (it3 != two_op.end()) rec = &it3->second;
                    }
                    if (!rec) { ok_bfb = false; return -1; }
                    int ra = ensure_val(rec->a, p1, p2, p3);
                    if (!ok_bfb) return -1;
                    int rb = ensure_val(rec->b, p1, p2, ra);
                    if (!ok_bfb) return -1;
                    int dst = alloc_reg(p1, p2, p3);
                    if (dst < 0) { ok_bfb = false; return -1; }
                    emit_ins(rec->op, ra, rb, dst);
                    last_used[dst] = lru_clock;
                    return dst;
                };

                vector<Int> unmet = targets;
                sort(unmet.begin(), unmet.end());
                unmet.erase(unique(unmet.begin(), unmet.end()), unmet.end());

                for (Int t : unmet) {
                    if (!ok_bfb) break;
                    if (val_reg.count(t)) continue;

                    unordered_map<Int, double> all_d;
                    for (Int v : pinned_vals) all_d[v] = 0.0;
                    for (const auto &kv : one_op) all_d[kv.first] = val_reg.count(kv.first) ? 0.0 : 1.0;
                    for (const auto &kv : two_op) all_d[kv.first] = val_reg.count(kv.first) ? 0.0 : 2.0;

                    vector<BeamNode> beam = {{0.0, 0.0, t, {}}};
                    bool has_best = false;
                    double best_cost = 1e18;
                    vector<BStep> best_path;

                    for (int d = 0; d < max_depth; ++d) {
                        vector<BeamNode> nxt;
                        for (const auto &bn : beam) {
                            auto it_d = all_d.find(bn.v);
                            if (it_d != all_d.end()) {
                                double tc = bn.csf + it_d->second;
                                if (!has_best || tc < best_cost) {
                                    has_best = true; best_cost = tc;
                                    best_path = bn.path;
                                    best_path.push_back({'+', bn.v, 0, 0});
                                }
                                continue;
                            }
                            for (Int c : offs) {
                                double cc = (c == 0) ? 0.0 : all_d[c];
                                for (int si = 0; si < 2; ++si) {
                                    char sgn = (si == 0) ? '+' : '-';
                                    BigInt bu = (si == 0) ? (BigInt(bn.v) - BigInt(c)) : (BigInt(bn.v) + BigInt(c));
                                    if (bu <= 1 || bu > BigInt(limit)) continue;
                                    Int u = Int(bu);
                                    auto it_u = all_d.find(u);
                                    if (it_u != all_d.end()) {
                                        double tc = bn.csf + it_u->second + cc + (c ? 1.0 : 0.0);
                                        if (!has_best || tc < best_cost) {
                                            has_best = true; best_cost = tc;
                                            best_path = bn.path;
                                            best_path.push_back({sgn, u, c, 1});
                                        }
                                    }
                                }
                            }
                            for (size_t di = 0; di < divs.size(); ++di) {
                                Int div = divs[di];
                                if (div > bn.v + offs.back()) continue;
                                Int rem = bn.v % div;
                                Int targets_mod[2] = {rem, (rem == 0) ? 0 : (div - rem)};
                                for (int si = 0; si < 2; ++si) {
                                    char sgn = (si == 0) ? '+' : '-';
                                    Int key = targets_mod[si];
                                    const auto &mb = mod_buckets[di];
                                    auto it = lower_bound(mb.begin(), mb.end(), make_pair(key, Int(-1)));
                                    for (; it != mb.end() && it->first == key; ++it) {
                                        Int c = it->second;
                                        BigInt bu = (si == 0) ? (BigInt(bn.v) - BigInt(c)) : (BigInt(bn.v) + BigInt(c));
                                        if (bu < BigInt(div) || bu > BigInt(limit)) continue;
                                        Int u = Int(bu);
                                        Int q = u / div;
                                        if (q <= 0) continue;
                                        double cc = (c == 0) ? 0.0 : all_d[c];
                                        double step_c = 1.0 + (c ? 1.0 : 0.0) + all_d[div] + cc;
                                        int bl = 64 - __builtin_clzll((unsigned long long)max<Int>(1, q));
                                        double sc = bn.csf + step_c + bl * 0.45;
                                        auto p2 = bn.path;
                                        p2.push_back({sgn, div, c, 2});
                                        nxt.push_back({sc, bn.csf + step_c, q, move(p2)});
                                    }
                                }
                            }
                        }
                        if (nxt.empty()) break;
                        sort(nxt.begin(), nxt.end(), [](const BeamNode &a, const BeamNode &b) { return a.sc < b.sc; });
                        unordered_set<Int> seen_q;
                        beam.clear();
                        for (auto &bn : nxt) {
                            if (seen_q.insert(bn.v).second) {
                                beam.push_back(move(bn));
                                if ((int)beam.size() >= width) break;
                            }
                        }
                        if (has_best && !beam.empty() && best_cost <= beam[0].csf + 1.5) break;
                    }

                    if (!has_best) { ok_bfb = false; break; }
                    const auto &last = best_path.back();
                    int cur_r = -1;
                    if (last.kind == 0) {
                        cur_r = ensure_val(last.u_or_div, acc_r, -1, -1);
                        if (!ok_bfb) break;
                        if (best_path.size() == 1) continue;
                    } else {
                        int ru = ensure_val(last.u_or_div, acc_r, -1, -1);
                        if (!ok_bfb) break;
                        if (last.c > 0) {
                            int rc = ensure_val(last.c, acc_r, ru, -1);
                            if (!ok_bfb) break;
                            emit_ins(last.sgn, ru, rc, acc_r);
                            cur_r = acc_r;
                        } else {
                            cur_r = ru;
                        }
                    }
                    for (int idx = (int)best_path.size() - 2; idx >= 0; --idx) {
                        const auto &st = best_path[idx];
                        int rdiv = ensure_val(st.u_or_div, acc_r, cur_r, -1);
                        if (!ok_bfb) break;
                        if (st.c > 0) {
                            int rc = ensure_val(st.c, acc_r, cur_r, rdiv);
                            if (!ok_bfb) break;
                            emit_ins('*', cur_r, rdiv, acc_r);
                            emit_ins(st.sgn, acc_r, rc, acc_r);
                        } else {
                            emit_ins('*', cur_r, rdiv, acc_r);
                        }
                        cur_r = acc_r;
                    }
                }
            }

            if (!ok_bfb) {
                cout << "0\n" << flush;
            } else {
                cout << prog.size();
                for (const auto &ins : prog) cout << " " << ins.op << " " << ins.ra << " " << ins.rb << " " << ins.dst;
                cout << "\n" << flush;
            }
        }
    }
    return 0;
}