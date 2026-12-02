
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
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
    void add(Int v, int a, int b, char op, int cost) {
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
    void build(const vector<Int> &leaves) {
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
        for (int i = 0; i < limit_n1; i++) {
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
        for (auto it = done.rbegin(); it != done.rend() && leaves.size() < 56; ++it) add(*it);
        for (auto it = order.rbegin(); it != order.rend() && leaves.size() < 60; ++it) add(*it);
        d.build(leaves);
    }

    void solve_full() {
        setup();
        Dictionary d(limit);
        set<Int> done;
        int last_built_done = -1;
        const int dict_rebuild_stride = 4;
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
        setup();
        Dictionary d(limit);
        set<Int> done;
        build_leaves(d, done);
        vector<vector<OpNode>> all_chains;
        for (Int target : targets) {
            if (target <= 0 || target > limit) continue;
            if (find(starts.begin(), starts.end(), target) != starts.end()) continue;
            Search s(d, width, top_k);
            s.run(target);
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
                    }
                } catch (...) {}
                defs = move(defs_bak); args = move(args_bak); order = move(order_bak);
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
        set<Int> placed(starts.begin(), starts.end()), visiting;
        vector<Int> sequence;
        auto visit = [&](auto &&self, Int v) -> void {
            if (placed.count(v) || visiting.count(v) || !args.count(v)) return;
            visiting.insert(v);
            auto [a, b] = args.at(v);
            self(self, a); self(self, b);
            visiting.erase(v); placed.insert(v); sequence.push_back(v);
        };
        for (Int t : targets) visit(visit, t);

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
        auto emit = [&](auto &&self, Int v, uint64_t locked) -> int {
            auto found = find(bank.begin(), bank.end(), v);
            if (found != bank.end()) return int(found - bank.begin());
            if (!args.count(v) || !defs.count(v)) throw runtime_error("missing def");
            auto [a, b] = args.at(v);
            int ra = self(self, a, locked);
            uint64_t next_lock = locked | ((ra >= 0 && ra < 64) ? (1ULL << ra) : 0ULL);
            int rb = self(self, b, next_lock);
            int rd = -1, latest = -1;
            for (int k = 0; k < num_regs; k++) {
                Int old = bank[k];
                if (k < 64 && ((next_lock >> k) & 1ULL)) continue;
                if (seeds.count(old) && !uses[old].empty()) continue;
                if (!old) { rd = k; break; }
                int nextuse = uses[old].empty() ? 1000000 : uses[old].back();
                if (nextuse > latest) { rd = k; latest = nextuse; }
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
            emit(emit, v, 0);
        }
        return program;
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
        if (it == defs.end()) return true; // missing dep treated invalid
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

        // Prioritize up to 96 nodes for 1-op MITM index: starts + small + hubs + powers of 2
        vector<Int> cand_pool;
        unordered_set<Int> cand_seen;
        auto push_c = [&](Int v) {
            if (cand_seen.insert(v).second) cand_pool.push_back(v);
        };
        for (Int s : starts) if (cur_pool.count(s)) push_c(s);
        for (Int v : sp) if ((v & (v - 1)) == 0 && cand_pool.size() < 48) push_c(v);
        for (Int v : sp) if (v <= 4096 && cand_pool.size() < 72) push_c(v);
        for (Int t : unmet) if (cur_pool.count(t) && cand_pool.size() < 88) push_c(t);
        for (Int v : sp) if (cand_pool.size() < 96) push_c(v);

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

            // 1-op check from cur_pool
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

            // 2-op check: 1-op + cur_pool, OR shifted << k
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
                    // Shifted 2-op: diff = (q << k) where q and (1<<k) in cur_pool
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

            // 3-op MITM check: 1-op (+) 1-op, or shifted 3-op, or q*a +/- r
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
                    }
                }
            }

            if (!found) return false;
            for (const auto &nd : sol) emit_node(nd);
            if (added.size() > removed.size()) return false;
        }

        if (added.size() <= removed.size()) {
            for (Int r : removed) defs.erase(r);
            for (const auto &nd : added) defs[nd.val] = nd;
            defs = prune_dead_nodes(sset, unmet, defs);
            if (defs.size() < best_defs.size()) best_defs = defs;
            return true;
        }
        return false;
    };

    for (int sw = 0; sw < sweeps; ++sw) {
        vector<Int> nodes;
        nodes.reserve(defs.size());
        for (const auto &kv : defs) nodes.push_back(kv.first);
        shuffle(nodes.begin(), nodes.end(), rng);

        // Pass A: single-root destroy + <=3-op MITM + plateau walk
        for (Int root : nodes) {
            if (!defs.count(root)) continue;
            try_destroy_and_rebuild({root});
        }

        // Pass B: 2-helper / sibling cluster destroy
        vector<Int> cur_nodes;
        for (const auto &kv : defs) cur_nodes.push_back(kv.first);
        shuffle(cur_nodes.begin(), cur_nodes.end(), rng);
        size_t pair_budget = min<size_t>(cur_nodes.size(), 60);
        for (size_t i = 0; i + 1 < pair_budget; i += 2) {
            Int u = cur_nodes[i], v = cur_nodes[i + 1];
            if (defs.count(u) && defs.count(v)) try_destroy_and_rebuild({u, v});
        }

        // Pass C: E-Graph distributive factoring: x*c1 +/- x*c2 -> x*(c1 +/- c2)
        unordered_map<Int, vector<pair<Int, Int>>> by_fac;
        for (const auto &kv : defs) {
            if (kv.second.op == '*') {
                by_fac[kv.second.a].push_back({kv.second.b, kv.first});
                if (kv.second.b != kv.second.a) by_fac[kv.second.b].push_back({kv.second.a, kv.first});
            }
        }
        for (const auto &fk : by_fac) {
            Int xf = fk.first;
            const auto &ps = fk.second;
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
    }

    vector<OpNode> out;
    out.reserve(best_defs.size());
    for (const auto &kv : best_defs) out.push_back(kv.second);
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
        if (cmd == "PING") {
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
        }
    }
    return 0;
}
