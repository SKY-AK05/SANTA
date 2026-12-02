#include <algorithm>
#include <chrono>
#include <cstdint>
#include <functional>
#include <iostream>
#include <sstream>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std;
using Int = long long;
using BigInt = __int128;

static inline bool safe_apply_op(char op, Int a, Int b, Int limit, Int &out) {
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

struct RegIns { char op; int ra, rb, dst; };
struct OneOp { char op; Int a, b; };
struct BStep { char sgn; Int u_or_div, c; int kind; };
struct BeamNode { double sc, csf; Int v; vector<BStep> path; };

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    while (getline(cin, line)) {
        if (line.empty()) continue;
        istringstream iss(line);
        Int limit; int nreg, width, max_depth, ns, nt;
        iss >> limit >> nreg >> width >> max_depth >> ns >> nt;
        vector<Int> starts(ns), targets(nt);
        for (auto &x : starts) iss >> x;
        for (auto &x : targets) iss >> x;

        auto t0 = chrono::steady_clock::now();
        vector<RegIns> prog;
        vector<Int> reg_val(nreg, -1);
        unordered_map<Int, int> val_reg;
        unordered_set<Int> pinned_vals;
        bool ok_bfb = (nreg >= ns + 12);

        int lru_clock = 0;
        vector<int> last_used(nreg, 0);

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
            last_used[dst] = ++lru_clock;
            prog.push_back({op, ra, rb, dst});
            return out;
        };

        if (ok_bfb) {
            for (int i = 0; i < ns; ++i) {
                reg_val[i] = starts[i];
                val_reg[starts[i]] = i;
                pinned_vals.insert(starts[i]);
                last_used[i] = ++lru_clock;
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
                if (br.first <= limit && !val_reg.count(br.first) && next_pin < nreg - 10) {
                    if (val_reg.count(br.second.a) && val_reg.count(br.second.b)) {
                        emit_ins(br.second.op, val_reg[br.second.a], val_reg[br.second.b], next_pin);
                        if (!ok_bfb) break;
                        pinned_vals.insert(br.first);
                        next_pin++;
                    }
                }
            }

            // Add dense multi-scale LRU-evictable basis hubs (up to ~24 live regs total)
            vector<Int> core_vals(pinned_vals.begin(), pinned_vals.end());
            sort(core_vals.begin(), core_vals.end());
            int hub_r = next_pin;
            int max_hub_regs = max(next_pin, min(nreg - nt - 4, 24));
            for (Int sv : starts) {
                for (Int cv : core_vals) {
                    if (hub_r >= max_hub_regs) break;
                    if (cv == sv || cv < 2 || cv > 65536) continue;
                    for (char op : {'+', '*'}) {
                        if (hub_r >= max_hub_regs) break;
                        Int out = 0;
                        if (safe_apply_op(op, sv, cv, limit, out) && !val_reg.count(out)) {
                            emit_ins(op, val_reg[sv], val_reg[cv], hub_r++);
                        }
                    }
                }
            }
            vector<Int> cur_live;
            for (const auto &kv : val_reg) if (kv.first >= 256 && kv.first <= 65536) cur_live.push_back(kv.first);
            sort(cur_live.begin(), cur_live.end());
            for (size_t i = 0; i < cur_live.size() && hub_r < max_hub_regs; ++i) {
                for (size_t j = i; j < cur_live.size() && hub_r < max_hub_regs; ++j) {
                    Int out = 0;
                    if (safe_apply_op('*', cur_live[i], cur_live[j], min(limit, Int(1LL << 31)), out) && !val_reg.count(out)) {
                        emit_ins('*', val_reg[cur_live[i]], val_reg[cur_live[j]], hub_r++);
                    }
                }
            }

            vector<Int> base_vals;
            for (const auto &kv : val_reg) base_vals.push_back(kv.first);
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
                    if (b > 500000LL) continue;
                    for (char op : {'+', '-', '*'}) {
                        Int x = a, y = b, out = 0;
                        if (op == '-' && x < y) swap(x, y);
                        if (safe_apply_op(op, x, y, 500000LL, out) && out >= 7 &&
                            !val_reg.count(out) && !one_op.count(out) && !two_op.count(out)) {
                            two_op[out] = {op, x, y};
                            if (two_op.size() >= 1200) break;
                        }
                    }
                    if (two_op.size() >= 1200) break;
                }
                if (two_op.size() >= 1200) break;
            }

            vector<Int> divs, offs;
            offs.push_back(0);
            for (Int v : base_vals) {
                if (v >= 7 && v <= 2000000000LL) divs.push_back(v);
                if (v <= 5000000LL) offs.push_back(v);
            }
            for (const auto &kv : one_op) {
                if (kv.first >= 7 && kv.first <= 2000000000LL) divs.push_back(kv.first);
                if (kv.first <= 5000000LL) offs.push_back(kv.first);
            }
            for (const auto &kv : two_op) {
                divs.push_back(kv.first);
            }
            sort(divs.rbegin(), divs.rend());
            divs.erase(unique(divs.begin(), divs.end()), divs.end());
            sort(offs.begin(), offs.end());
            offs.erase(unique(offs.begin(), offs.end()), offs.end());

            vector<vector<pair<Int, Int>>> mod_buckets(divs.size());
            for (size_t di = 0; di < divs.size(); ++di) {
                Int dv = divs[di];
                mod_buckets[di].reserve(offs.size());
                for (Int c : offs) mod_buckets[di].push_back({c % dv, c});
                sort(mod_buckets[di].begin(), mod_buckets[di].end());
            }

            auto alloc_reg = [&](int p1, int p2, int p3) -> int {
                for (int r = next_pin; r < nreg; ++r) {
                    if (reg_val[r] < 0 && r != p1 && r != p2 && r != p3) return r;
                }
                int best_r = -1, best_t = 1e9;
                for (int r = next_pin; r < nreg; ++r) {
                    if (r != p1 && r != p2 && r != p3 && !pinned_vals.count(reg_val[r]) && last_used[r] < best_t) {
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
                return dst;
            };

            vector<Int> unmet = targets;
            sort(unmet.begin(), unmet.end());
            unmet.erase(unique(unmet.begin(), unmet.end()), unmet.end());

            for (Int t : unmet) {
                if (!ok_bfb) break;
                if (val_reg.count(t)) { pinned_vals.insert(t); continue; }

                unordered_map<Int, double> all_d;
                for (const auto &kv : val_reg) all_d[kv.first] = 0.0;
                for (const auto &kv : one_op) if (!all_d.count(kv.first)) all_d[kv.first] = 1.0;
                for (const auto &kv : two_op) if (!all_d.count(kv.first)) all_d[kv.first] = 2.0;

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
                        if (has_best && bn.csf + 1.0 >= best_cost) continue;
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
                                    if (has_best && bn.csf + step_c >= best_cost) continue;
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
                            if (int(beam.size()) >= width) break;
                        }
                    }
                }
                if (!has_best) { ok_bfb = false; break; }

                int acc_r = -1;
                int sz = int(best_path.size());
                const BStep &term = best_path[sz - 1];
                if (term.kind == 0) {
                    acc_r = ensure_val(term.u_or_div, -1, -1, -1);
                } else {
                    int ru = ensure_val(term.u_or_div, -1, -1, -1);
                    if (!ok_bfb) break;
                    int rc = ensure_val(term.c, ru, -1, -1);
                    if (!ok_bfb) break;
                    int dst = alloc_reg(ru, rc, -1);
                    if (dst < 0) { ok_bfb = false; break; }
                    emit_ins(term.sgn, ru, rc, dst);
                    acc_r = dst;
                }
                if (!ok_bfb) break;
                for (int idx = sz - 2; idx >= 0; --idx) {
                    const BStep &st = best_path[idx];
                    int rdiv = ensure_val(st.u_or_div, acc_r, -1, -1);
                    if (!ok_bfb) break;
                    int dst = alloc_reg(acc_r, rdiv, -1);
                    if (dst < 0) { ok_bfb = false; break; }
                    emit_ins('*', acc_r, rdiv, dst);
                    acc_r = dst;
                    if (st.c != 0) {
                        int rc = ensure_val(st.c, acc_r, -1, -1);
                        if (!ok_bfb) break;
                        int dst2 = alloc_reg(acc_r, rc, -1);
                        if (dst2 < 0) { ok_bfb = false; break; }
                        emit_ins(st.sgn, acc_r, rc, dst2);
                        acc_r = dst2;
                    }
                }
                if (!ok_bfb) break;
                pinned_vals.insert(t);
            }
        }
        auto t1 = chrono::steady_clock::now();
        double sec = chrono::duration<double>(t1 - t0).count();
        cout << "OK=" << ok_bfb << " OPS=" << prog.size() << " TIME=" << sec << "s\n" << flush;
    }
    return 0;
}
