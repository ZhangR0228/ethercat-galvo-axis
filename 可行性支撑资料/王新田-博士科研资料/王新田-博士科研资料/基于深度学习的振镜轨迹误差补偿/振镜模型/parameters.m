function pa= parameters()
%数据存储，参数设置
pa.m=6;
%%
% SMC1
pa.c11=600;%c1越小，响应越慢，c1越大，震荡越厉害
%%
% SMC2
pa.c12=8000;%c1越小，响应越慢，c1越大，震荡越厉害
pa.d=263.6;
%%
% pa.ee=5;
% pa.k=20;
% Ts = 1/16000; %s
% Tc = 2*Ts;
% Lq = 11.8e-3/1.732; % h
% R  = 2.8/1.732;   % omu
% m  = 6;   % kg
% d  = 0.001;  % Ns/m
% Km = 32;   %电机的电磁力常数，单位为N/A
% Ke = 21.4;    % Vs/m
% kvff =0;
end
