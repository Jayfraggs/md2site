# Engineering & Robotics Math Corpus

This corpus exercises KaTeX MathML rendering across physics, robotics kinematics, state estimation, and machine learning.

## Calculus, Algebra & Series

1. Einstein mass-energy equivalence: $E = mc^2$ and relativistic factor $\gamma = \frac{1}{\sqrt{1 - v^2/c^2}}$.
2. Quadratic formula roots: $x = \frac{-b \pm \sqrt{b^2 - 4ac}}{2a}$ for $a \neq 0$.
3. Fourier series expansion: $f(t) = a_0 + \sum_{n=1}^{\infty} \left(a_n \cos(n\omega_0 t) + b_n \sin(n\omega_0 t)\right)$.
4. Gaussian normalization integral:

$$
\int_{-\infty}^{\infty} e^{-x^2}\,dx = \sqrt{\pi}
$$

5. Multivariable gradient and divergence operators: $\nabla f = \left(\frac{\partial f}{\partial x}, \frac{\partial f}{\partial y}, \frac{\partial f}{\partial z}\right)$ and $\nabla \cdot \mathbf{E} = \frac{\rho}{\varepsilon_0}$.

6. Matrix determinant and real spaces: $A \in \mathbb{R}^{n\times m}$, trace identity $\operatorname{tr}(AB) = \operatorname{tr}(BA)$.

7. Piecewise activation (`cases` environment):

$$
\mathrm{ReLU}(x) = \begin{cases}
x & \text{if } x > 0 \\
0 & \text{if } x \le 0
\end{cases}
$$

8. Multi-line derivation (`aligned` environment):

$$
\begin{aligned}
\mathcal{L}(\theta) &= \sum_{i=1}^N \ell(y_i, \hat{y}_i) + \lambda \|\theta\|_2^2 \\
\theta_{t+1} &= \theta_t - \eta \nabla_\theta \mathcal{L}(\theta_t)
\end{aligned}
$$

9. Vector decorations: velocity $\dot{\mathbf{x}}$, acceleration $\ddot{\mathbf{x}}$, unit vector $\hat{\mathbf{n}}$, mean $\bar{x}$, estimate $\tilde{x}$.

## Robotics & Rigid-Body Kinematics

10. Planar rotation matrix about Z axis:

$$
R_z(\theta) = \begin{bmatrix}
\cos\theta & -\sin\theta & 0 \\
\sin\theta & \cos\theta & 0 \\
0 & 0 & 1
\end{bmatrix}
$$

11. Standard Denavit–Hartenberg homogeneous transform $T_{i-1}^i$:

$$
T_{i-1}^i = \begin{bmatrix}
\cos\theta_i & -\sin\theta_i\cos\alpha_i & \sin\theta_i\sin\alpha_i & a_i\cos\theta_i \\
\sin\theta_i & \cos\theta_i\cos\alpha_i & -\cos\theta_i\sin\alpha_i & a_i\sin\theta_i \\
0 & \sin\alpha_i & \cos\alpha_i & d_i \\
0 & 0 & 0 & 1
\end{bmatrix}
$$

12. Manipulator geometric Jacobian:

$$
\begin{bmatrix} \mathbf{v}_e \\ \boldsymbol{\omega}_e \end{bmatrix} = J(\mathbf{q})\dot{\mathbf{q}}, \qquad J_i = \begin{bmatrix} \mathbf{z}_{i-1} \times (\mathbf{p}_e - \mathbf{p}_{i-1}) \\ \mathbf{z}_{i-1} \end{bmatrix}
$$

13. Unit quaternion multiplication (`Hamiliton product`):

$$
q_1 \otimes q_2 = \begin{bmatrix}
w_1 w_2 - x_1 x_2 - y_1 y_2 - z_1 z_2 \\
w_1 x_2 + x_1 w_2 + y_1 z_2 - z_1 y_2 \\
w_1 y_2 - x_1 z_2 + y_1 w_2 + z_1 x_2 \\
w_1 z_2 + x_1 y_2 - y_1 x_2 + z_1 w_2
\end{bmatrix}
$$

14. Skew-symmetric cross-product operator $\lfloor \boldsymbol{\omega} \rfloor_\times$ and rotation derivative $\dot{R} = R \lfloor \boldsymbol{\omega} \rfloor_\times$.

## Estimation & Machine Learning

15. Kalman filter measurement update step (`gain`, `state`, and `covariance`):

$$
\begin{aligned}
K_k &= P_{k|k-1} H_k^\top \left(H_k P_{k|k-1} H_k^\top + R_k\right)^{-1} \\
\hat{x}_{k|k} &= \hat{x}_{k|k-1} + K_k \left(z_k - H_k \hat{x}_{k|k-1}\right) \\
P_{k|k} &= \left(I - K_k H_k\right) P_{k|k-1}
\end{aligned}
$$

16. Scaled dot-product attention using inline `\(...\)` and display `\[...\]`:

\[
\mathrm{Attention}(Q, K, V) = \mathrm{softmax}\!\left(\frac{QK^\top}{\sqrt{d_k}}\right)V
\]

17. Cross-entropy loss with temperature scaling $\tau > 0$:

```math
H(p, q) = -\sum_{c=1}^{C} y_c \log\left(\frac{\exp(z_c / \tau)}{\sum_{j=1}^C \exp(z_j / \tau)}\right)
```

18. Vector norm inside a Markdown table cell:

| Norm | Definition | Domain |
| --- | --- | --- |
| Euclidean | $\|x\|_2 = \sqrt{\sum_i x_i^2}$ | $x \in \mathbb{R}^n$ |
| Absolute | $|x|$ | $x \in \mathbb{R}$ |
