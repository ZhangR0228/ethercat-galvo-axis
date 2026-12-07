% sf=1000;fmin=0;fmax=0.5;% 滤波频率上下限
clear all
close all
%load('curve')
%load ('Point')% 四叶草
load('butterfly')
%load('butterfly_nurbs')
%load('star')
t_ab=20/15*0.4*1/8000;%采样间隔
wx=50;%截止频率
wy=50;

%%
%随意轨迹
% x=10*Seg(:,1);
% y=10*Seg(:,2);
%%
% 四叶草
% x=S(1,:);
% y=S(2,:);

%%
%星星
% x=star(:,1);
% y=star(:,2);
%%
%蝴蝶轨迹
P=pc';
% x=115/96*(P(:,1)'-55);
% y=68/58*(P(:,2)'-36);
 x=(P(:,1)'-55);
 y=(P(:,2)'-36);



curve=curve_main(x,y);%计算曲率
curve=[curve(1);curve;curve(length(curve))];
figure(10);
plot(curve,'b')%曲率轨迹
xlabel('Track point')
ylabel('Curvature(1/mm)')
grid on;
% axis equal
hold on
%%
figure(1);
plot(x,y,'b');%原始轨迹
grid on;
axis equal
hold on

g(1)=x(1);
g(2)=x(2);
for i=2:length(x)
%             g(i)=(w(i-1)*t_ab)*x(i-1)+(1-w(i-1)*t_ab)*g(i-1);%孙
        g(i)=(2-wx*t_ab)*g(i-1)/(wx*t_ab+2)+(wx*t_ab)*(x(i)+x(i-1))/(wx*t_ab+2);%王
end

h(1)=y(1);
h(2)=y(2);
for i=2:length(y)
 %             h(i)=(w(i-1)*t_ab)*y(i-1)+(1-w(i-1)*t_ab)*h(i-1);%孙
        h(i)=(2-wy*t_ab)*h(i-1)/(wy*t_ab+2)+(wy*t_ab)*(y(i)+y(i-1))/(wy*t_ab+2);%王
end
g=g';
h=h';
plot(g,h,'r');%迭代之后的轨迹，分配给进给轴

m(1)=0;m(2)=0;
for i=3:length(x)
    m(i)=x(i-1)-g(i);
end

n(1)=0;n(2)=0;
for i=3:length(y)
    n(i)=y(i-1)-h(i);
end
m=m';
n=n';
 plot(m,n,'g');%迭代之后的轨迹，分配给振镜



xlabel('X轴（mm）','FontName','微软雅黑','FontSize',15)
ylabel('Y轴（mm）','FontName','微软雅黑','FontSize',15)
% 获取当前坐标轴句柄
ax = gca;
% 设置坐标轴字号
set(ax, 'FontSize', 14); % 设置字号为14

% 创建图例
legend( '激光轨迹', '伺服轴轨迹','振镜轨迹','Location', 'best');
% 可选：自定义图例的其他属性
legend('boxoff'); % 关闭图例的边框
legend('FontSize', 12); % 设置图例文本的字体大小
