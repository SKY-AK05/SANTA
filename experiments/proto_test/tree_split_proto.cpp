#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <sstream>
#include <unordered_map>
#include <unordered_set>
#include <vector>
#include <cmath>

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

static constexpr Int SMALL_MAX = (1LL << 20); // 1,048,576

struct ExprDef {
    char op = 0;
    Int a = 0, b = 0;
    int cost = 99;
};

struct TreeSplitSolver {
    Int limit;
    int nreg;
    vector<Int> starts, targets;
    vector<int> small_cost;
    vector<ExprDef> small_def;
    unordered_map<Int, ExprDef> live_defs;
    unordered_set<Int> live_set;
    vector<Int> live_list;

    // Memoized solver per target
    unordered_map<Int, pair<int, ExprDef>> memo;

    TreeSplitSolver(Int limit, int nreg, vector<Int> s, vector<Int> t)
        : limit(limit), nreg(nreg), starts(move(s)), targets(move(t)),
          small_cost(SMALL_MAX + 1, 99), small_def(SMALL_MAX + 1) {}

    void add_live(Int v, char op = 0, Int a = 0, Int b = 0) {
        if (v <= 0 || v > limit) return;
        if (live_set.insert(v).second) {
            live_list.push_back(v);
            if (op != 0) live_defs[v] = {op, a, b, 0};
        }
    }

    void build_small_table() {
        // Seed starts + powers of 2
        vector<Int> seeds = starts;
        for (Int v : starts) add_live(v);
        if (!starts.empty()) {
            Int s0 = starts[0];
            add_live(1, '/', s0, s0);
            Int p = 1;
            for (int k = 1; k <= 50; ++k) {
                Int nxt = 0;
                if (!safe_op('+', p, p, limit, nxt)) break;
                if (k <= 6 || k == 8 || k == 10 || k == 12 || k == 16 || k == 20 || k == 24 || k == 32 || k == 40 || k == 48) {
                    add_live(nxt, '+', p, p);
                }
                p = nxt;
                if (p > limit) break;
            }
        }
        // Build cost 0..3 up to SMALL_MAX
        vector<Int> layer0 = live_list;
        for (Int v : layer0) {
            if (v <= SMALL_MAX) {
                small_cost[v] = 0;
                small_def[v] = {0, 0, 0, 0};
            }
        }
        vector<Int> layer1;
        auto try_add_small = [&](Int val, char op, Int a, Int b, int c, vector<Int> &out_vec) {
            if (val <= 0 || val > SMALL_MAX) return;
            if (c < small_cost[val]) {
                small_cost[val] = c;
                small_def[val] = {op, a, b, c};
                out_vec.push_back(val);
            }
        };
        for (size_t i = 0; i < layer0.size(); ++i) {
            for (size_t j = 0; j <= i; ++j) {
                Int a = layer0[i], b = layer0[j], out = 0;
                if (safe_op('+', a, b, SMALL_MAX, out)) try_add_small(out, '+', a, b, 1, layer1);
                if (safe_op('*', a, b, SMALL_MAX, out)) try_add_small(out, '*', a, b, 1, layer1);
                if (a > b && safe_op('-', a, b, SMALL_MAX, out)) try_add_small(out, '-', a, b, 1, layer1);
                if (b > a && safe_op('-', b, a, SMALL_MAX, out)) try_add_small(out, '-', b, a, 1, layer1);
                if (a > b && safe_op('/', a, b, SMALL_MAX, out)) try_add_small(out, '/', a, b, 1, layer1);
            }
        }
        vector<Int> layer2;
        for (Int a : layer1) {
            for (Int b : layer0) {
                Int out = 0;
                if (safe_op('+', a, b, SMALL_MAX, out)) try_add_small(out, '+', a, b, 2, layer2);
                if (safe_op('*', a, b, SMALL_MAX, out)) try_add_small(out, '*', a, b, 2, layer2);
                if (a > b && safe_op('-', a, b, SMALL_MAX, out)) try_add_small(out, '-', a, b, 2, layer2);
                if (b > a && safe_op('-', b, a, SMALL_MAX, out)) try_add_small(out, '-', b, a, 2, layer2);
            }
        }
        vector<Int> layer3;
        for (Int a : layer2) {
            for (Int b : layer0) {
                if (b > 4096) continue;
                Int out = 0;
                if (safe_op('+', a, b, SMALL_MAX, out)) try_add_small(out, '+', a, b, 3, layer3);
                if (safe_op('*', a, b, SMALL_MAX, out)) try_add_small(out, '*', a, b, 3, layer3);
                if (a > b && safe_op('-', a, b, SMALL_MAX, out)) try_add_small(out, '-', a, b, 3, layer3);
                if (b > a && safe_op('-', b, a, SMALL_MAX, out)) try_add_small(out, '-', b, a, 3, layer3);
            }
        }
    }

    int cost_of(Int v, int depth, int max_depth) {
        if (v <= 0 || v > limit) return 999;
        if (live_set.count(v)) return 0;
        if (v <= SMALL_MAX && small_cost[v] <= 3) return small_cost[v];
        auto it = memo.find(v);
        if (it != memo.end() && it->second.first < 999) return it->second.first;
        if (depth >= max_depth) {
            // Greedy NAF-like fallback
            int bl = 64 - __builtin_clzll((unsigned long long)v);
            return bl;
        }

        int best_c = 999;
        ExprDef best_e;

        // 1. Direct diff against live_list
        for (Int a : live_list) {
            if (a == v) return 0;
            Int d = (v > a) ? (v - a) : (a - v);
            if (d <= SMALL_MAX && small_cost[d] <= 3) {
                int c = 1 + small_cost[d];
                if (c < best_c) {
                    best_c = c;
                    best_e = (v > a) ? ExprDef{'+', a, d, c} : ExprDef{'-', a, d, c};
                }
            }
        }

        // 2. Split against live_list (powers of 2 + prev targets + starts)
        for (Int a : live_list) {
            if (a <= 1 || a >= v) continue;
            Int q = v / a, r = v % a;
            if (r == 0) {
                int cq = cost_of(q, depth + 1, max_depth);
                if (1 + cq < best_c) {
                    best_c = 1 + cq;
                    best_e = {'*', q, a, best_c};
                }
            } else {
                // v = q*a + r
                if (r <= SMALL_MAX && small_cost[r] <= 3) {
                    int cq = cost_of(q, depth + 1, max_depth);
                    int c = 2 + cq + small_cost[r];
                    if (c < best_c) {
                        best_c = c;
                        best_e = {'+', q * a, r, c};
                    }
                } else if (q <= SMALL_MAX && small_cost[q] <= 3 && r < v / 2) {
                    int cr = cost_of(r, depth + 1, max_depth);
                    int c = 2 + small_cost[q] + cr;
                    if (c < best_c) {
                        best_c = c;
                        best_e = {'+', q * a, r, c};
                    }
                }
                // v = (q+1)*a - (a-r)
                Int ar = a - r;
                if (BigInt(q + 1) * BigInt(a) <= BigInt(limit) && ar <= SMALL_MAX && small_cost[ar] <= 3) {
                    int cq1 = cost_of(q + 1, depth + 1, max_depth);
                    int c = 2 + cq1 + small_cost[ar];
                    if (c < best_c) {
                        best_c = c;
                        best_e = {'-', (q + 1) * a, ar, c};
                    }
                }
            }
        }

        // 3. Smooth / small-divisor exact split v +- r = q * d
        static const int small_divs[] = {2,3,4,5,6,7,8,9,10,11,12,15,16,18,24,25,32,64,100,128,256,512,1024,4096};
        for (int dv : small_divs) {
            if (dv >= v || dv > SMALL_MAX || small_cost[dv] > 2) continue;
            Int r = v % dv;
            if (r == 0) {
                int cq = cost_of(v / dv, depth + 1, max_depth);
                int c = 1 + small_cost[dv] + cq;
                if (c < best_c) {
                    best_c = c;
                    best_e = {'*', v / dv, dv, c};
                }
            }
        }

        memo[v] = {best_c, best_e};
        return best_c;
    }
};

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        istringstream iss(line);
        Int limit; int nreg, ns, nt;
        iss >> limit >> nreg >> ns >> nt;
        vector<Int> s(ns), t(nt);
        for (auto &x : s) iss >> x;
        for (auto &x : t) iss >> x;
        sort(t.begin(), t.end());

        auto t0 = chrono::steady_clock::now();
        TreeSplitSolver solver(limit, nreg, s, t);
        solver.build_small_table();
        int total_est = 0;
        for (Int tv : t) {
            int c = solver.cost_of(tv, 0, 4);
            total_est += c;
            solver.add_live(tv);
        }
        auto t1 = chrono::steady_clock::now();
        double sec = chrono::duration<double>(t1 - t0).count();
        cout << "EST_OPS=" << total_est << " time=" << sec << "s\n" << flush;
    }
    return 0;
}
