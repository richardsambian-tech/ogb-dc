function results = paperA_proto_matlab()
% PAPERA_PROTO_MATLAB  Paper A prototype LP (v0.1), MATLAB linprog version.
% Same model as paperA_proto.py, written independently for a cross-check.
%
% One weather year (2014), hourly, islanded, minimize annualized cost,
% zero unserved load, cyclic battery and H2 inventories.
% Provisional inputs: base column of PaperA_Input_Assumptions_v0.1.xlsx.
%
% Variable order: [Cw Cpv Eb Pel Eh Pfc Pg | w s bc bd soc el h fc g]
% (7 capacities, then 9 hourly blocks of length T)
%
% Requires: profiles_2014.csv in the current folder, Optimization Toolbox.

d   = readtable('profiles_2014.csv');
CFs = d.SolarCF;  CFw = d.WindCF;
T   = height(d);  L = 100;

i   = 0.07;
crf = @(n) i*(1+i)^n / ((1+i)^n - 1);

% Annualized capacity cost: (CAPEX*CRF + FOM)*1000, $/MW-yr or $/MWh-yr
cap = [ (1600*crf(25) + 43  )*1000      % Cw   wind
        ( 900*crf(30) + 15  )*1000      % Cpv  PV (provisional, see input P1)
        ( 250*crf(15) + 5   )*1000      % Eb   battery, per MWh
        (1500*crf(20) + 45  )*1000      % Pel  electrolyzer
        (  15*crf(30) + 0.18)*1000      % Eh   H2 storage, per MWh-H2
        (1500*crf(15) + 45  )*1000      % Pfc  fuel cell
        (1100*crf(30) + 15  )*1000 ];   % Pg   CCGT

VAR_G  = 6266/1000*4.5 + 3.4;   % CCGT fuel + VOM, $/MWh (= 31.6)
VAR_FC = 10;  VAR_EL = 2;
ec = 0.96; ed = 0.96; eel = 0.70; efc = 0.55; CRATE = 0.25;
SOCMIN = 0.20; SOCMAX = 0.95; HMIN = 0.10; HMAX = 0.95;

NC = 7;
W=1; S=2; BC=3; BD=4; SOC=5; EL=6; H=7; FC=8; G=9;
N  = NC + 9*T;
col = @(k) NC + (k-1)*T + (1:T);      % column indices of hourly block k

c = zeros(N,1);
c(1:NC)    = cap;
c(col(G))  = VAR_G;
c(col(FC)) = VAR_FC;
c(col(EL)) = VAR_EL;

I  = speye(T);
Sh = sparse(1:T, [2:T 1], 1, T, T);   % picks x(t+1), cyclic (hour T wraps to hour 1)
o  = ones(T,1);

% ---- Equality constraints
Aeq = [ blockRow({W,I, S,I, BD,I, FC,I, G,I, BC,-I, EL,-I}, [], [])   % energy balance
        blockRow({SOC,Sh-I, BC,-ec*I, BD,(1/ed)*I},          [], [])   % battery SOC (cyclic)
        blockRow({H,Sh-I,   EL,-eel*I, FC,(1/efc)*I},        [], []) ];% H2 inventory (cyclic)
beq = [ L*o; zeros(T,1); zeros(T,1) ];

% ---- Inequality constraints (A*x <= 0)
Aub = [ blockRow({W,I},   1, -CFw)            % wind <= Cw*CF (curtailment allowed)
        blockRow({S,I},   2, -CFs)            % PV   <= Cpv*CF
        blockRow({BC,I},  3, -CRATE*o)        % charge    <= Eb/4
        blockRow({BD,I},  3, -CRATE*o)        % discharge <= Eb/4
        blockRow({SOC,I}, 3, -SOCMAX*o)       % SOC <= 0.95*Eb
        blockRow({SOC,-I},3,  SOCMIN*o)       % SOC >= 0.20*Eb
        blockRow({EL,I},  4, -o)              % electrolyzer <= Pel
        blockRow({H,I},   5, -HMAX*o)         % H2 <= 0.95*Eh
        blockRow({H,-I},  5,  HMIN*o)         % H2 >= 0.10*Eh
        blockRow({FC,I},  6, -o)              % fuel cell <= Pfc
        blockRow({G,I},   7, -o) ];           % CCGT <= Pg
bub = zeros(size(Aub,1),1);

cases = { 'A_gas_only',            {'gas'}
          'B_wind_pv_gas',         {'wind','pv','gas'}
          'C_renewable_H2_no_gas', {'wind','pv','batt','el','h2s','fc'}
          'D_all',                 {'wind','pv','batt','el','h2s','fc','gas'} };
names = {'wind','pv','batt','el','h2s','fc','gas'};
algs  = {'default','interior-point'};

rows = {};
for a = 1:numel(algs)
    for k = 1:size(cases,1)
        lb = zeros(N,1);  ub = inf(N,1);
        ub(find(~ismember(names, cases{k,2}))) = 0;   % disallowed technologies fixed at 0

        if strcmp(algs{a},'default')
            opts = optimoptions('linprog','Display','off');
        else
            opts = optimoptions('linprog','Algorithm',algs{a},'Display','off');
        end
        tic;
        [x,fval,flag,out] = linprog(c,Aub,bub,Aeq,beq,lb,ub,opts);
        sec = toc;
        if flag ~= 1
            warning('%s / %s: exitflag %d (%s)', cases{k,1}, algs{a}, flag, out.message);
            continue
        end
        lcoe = fval/(L*T);
        fprintf('%-24s %-15s %6.1f s | LCOE %7.2f $/MWh | W %7.2f PV %7.2f Bat %8.2f EL %6.2f H2 %9.2f FC %6.2f CCGT %6.2f\n', ...
            cases{k,1}, out.algorithm, sec, lcoe, x(1:NC));
        rows(end+1,:) = {cases{k,1}, string(out.algorithm), lcoe, fval, ...
            x(1), x(2), x(3), x(4), x(5), x(6), x(7), ...
            sum(x(col(G))), sum(x(col(FC))), sec}; %#ok<AGROW>
    end
end

results = cell2table(rows, 'VariableNames', {'case','algorithm','LCOE_USD_MWh', ...
    'annual_cost_USD','Wind_MW','PV_MW','Batt_MWh','Elec_MW','H2_MWh','FC_MW', ...
    'CCGT_MW','gas_MWh','fc_MWh','seconds'});
writetable(results, 'results_matlab.csv');
disp(results);

    % ---- nested helper: one T-row block of the constraint matrix
    function M = blockRow(pairs, capj, capv)
        % pairs = {block, TxT matrix, block, TxT matrix, ...}
        % capj/capv = capacity column index and its T x 1 coefficient
        M = sparse(T, N);
        for p = 1:2:numel(pairs)
            M(:, col(pairs{p})) = pairs{p+1};
        end
        if ~isempty(capj)
            M(:, capj) = capv;
        end
    end
end
